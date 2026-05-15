#!/bin/bash
# Jetson Nano AI Lab - Service Manager
# Usage: ./jetson-services.sh [start|stop|restart|status|pull|logs]

set -e

DASHBOARD_IMAGE="quay.io/mouachan/jetson-dashboard:latest"
FRAUD_IMAGE="quay.io/mouachan/jetson-fraud-detector:latest"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

banner() {
    echo -e "${CYAN}"
    echo "  +-----------------------------------------+"
    echo "  |  JETSON NANO 4GB - AI MODEL LAB         |"
    echo "  |  Service Manager                        |"
    echo "  +-----------------------------------------+"
    echo -e "${NC}"
}

start_dashboard() {
    if sudo docker ps --format '{{.Names}}' | grep -q '^jetson-dashboard$'; then
        echo -e "${YELLOW}[dashboard]${NC} already running"
        return
    fi
    sudo docker rm -f jetson-dashboard 2>/dev/null || true
    sudo docker run -d \
        --name jetson-dashboard \
        --restart unless-stopped \
        -p 8080:8080 \
        -v /proc:/host/proc:ro \
        -v /mnt/data/models:/mnt/data/models:ro \
        --pid=host \
        "$DASHBOARD_IMAGE"
    echo -e "${GREEN}[dashboard]${NC} started on port 8080"
}

start_fraud() {
    if sudo docker ps --format '{{.Names}}' | grep -q '^fraud-detector$'; then
        echo -e "${YELLOW}[fraud-detector]${NC} already running"
        return
    fi
    sudo docker rm -f fraud-detector 2>/dev/null || true
    sudo docker run -d \
        --name fraud-detector \
        --restart unless-stopped \
        --runtime nvidia \
        -e PYTHONIOENCODING=utf-8 \
        -v /mnt/data/models:/models:ro \
        "$FRAUD_IMAGE"
    echo -e "${GREEN}[fraud-detector]${NC} started (TensorRT FP16)"
}

stop_all() {
    echo -e "${RED}Stopping all services...${NC}"
    sudo docker rm -f jetson-dashboard fraud-detector 2>/dev/null || true
    echo -e "${GREEN}All services stopped${NC}"
}

status() {
    echo -e "${CYAN}=== Docker Containers ===${NC}"
    sudo docker ps -a --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}\t{{.Image}}" \
        --filter "name=jetson-dashboard" \
        --filter "name=fraud-detector"
    echo ""
    echo -e "${CYAN}=== GPU ===${NC}"
    cat /sys/devices/gpu.0/load 2>/dev/null && echo "/1000" || echo "N/A"
    echo ""
    echo -e "${CYAN}=== Memory ===${NC}"
    free -h | head -2
}

pull_images() {
    echo -e "${CYAN}Pulling latest images...${NC}"
    sudo docker pull "$DASHBOARD_IMAGE"
    sudo docker pull "$FRAUD_IMAGE"
    echo -e "${GREEN}Done${NC}"
}

show_logs() {
    local svc="${2:-jetson-dashboard}"
    echo -e "${CYAN}Logs for ${svc}:${NC}"
    sudo docker logs --tail 30 -f "$svc"
}

case "${1:-status}" in
    start)
        banner
        start_dashboard
        start_fraud
        echo ""
        echo -e "${GREEN}Dashboard: http://$(hostname -I | awk '{print $1}'):8080${NC}"
        ;;
    stop)
        stop_all
        ;;
    restart)
        stop_all
        sleep 2
        banner
        start_dashboard
        start_fraud
        echo ""
        echo -e "${GREEN}Dashboard: http://$(hostname -I | awk '{print $1}'):8080${NC}"
        ;;
    pull)
        pull_images
        ;;
    update)
        pull_images
        stop_all
        sleep 2
        banner
        start_dashboard
        start_fraud
        echo ""
        echo -e "${GREEN}Updated and restarted${NC}"
        ;;
    logs)
        show_logs "$@"
        ;;
    status)
        banner
        status
        ;;
    *)
        echo "Usage: $0 {start|stop|restart|status|pull|update|logs [container]}"
        echo ""
        echo "  start    - Start all AI services"
        echo "  stop     - Stop all services"
        echo "  restart  - Restart all services"
        echo "  status   - Show service status"
        echo "  pull     - Pull latest images from quay.io"
        echo "  update   - Pull + restart (deploy new version)"
        echo "  logs     - Tail logs (default: jetson-dashboard)"
        exit 1
        ;;
esac
