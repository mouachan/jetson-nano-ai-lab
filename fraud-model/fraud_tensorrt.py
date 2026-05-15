#!/usr/bin/env python3
"""Fraud detection model — TensorRT inference on Jetson Nano"""

import time
import numpy as np
import tensorrt as trt
import pycuda.driver as cuda
import pycuda.autoinit  # noqa: F401

ENGINE_PATH = "/models/fraud_detector.engine"
BATCH = 32

logger = trt.Logger(trt.Logger.WARNING)
with open(ENGINE_PATH, "rb") as f:
    engine = trt.Runtime(logger).deserialize_cuda_engine(f.read())

context = engine.create_execution_context()
context.set_binding_shape(0, (BATCH, 30))

h_input = cuda.pagelocked_empty((BATCH, 30), dtype=np.float32)
h_output = cuda.pagelocked_empty((BATCH, 1), dtype=np.float32)
d_input = cuda.mem_alloc(h_input.nbytes)
d_output = cuda.mem_alloc(h_output.nbytes)
stream = cuda.Stream()

print("=== Fraud Detection - TensorRT FP16 ===")
print("    Engine : " + ENGINE_PATH)
print("    Input  : 30 features (amount, time, v1-v28)")
print("    Batch  : %d transactions" % BATCH)
print("    Output : fraud probability [0-1]")
print()

total = 0
frauds = 0
start = time.time()

while True:
    np.copyto(h_input, np.random.randn(BATCH, 30).astype(np.float32))

    cuda.memcpy_htod_async(d_input, h_input, stream)
    context.execute_async_v2(
        bindings=[int(d_input), int(d_output)], stream_handle=stream.handle
    )
    cuda.memcpy_dtoh_async(h_output, d_output, stream)
    stream.synchronize()

    batch_frauds = int((h_output > 0.5).sum())
    total += BATCH
    frauds += batch_frauds

    elapsed = time.time() - start
    tps = total / elapsed if elapsed > 0 else 0

    print(
        f"\r[inference] {total:>8d} tx | "
        f"{frauds:>5d} frauds ({100*frauds/total:.1f}%) | "
        f"{tps:.0f} tx/s",
        end="", flush=True,
    )

    time.sleep(0.1)
