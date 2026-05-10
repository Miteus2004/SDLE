# Kill old Python storage_node processes
pkill -9 -f "storage_node.py" 2>/dev/null
pkill -9 -f "load_balancer.py" 2>/dev/null

# Also try to kill by port to be safe
lsof -ti:5555,5556,5557,6000,6001 2>/dev/null | xargs kill -9 2>/dev/null
sleep 1

echo "Starting 3-node Dynamo cluster + 2 Proxies..."

# Start node 1
python3 -m src.dynamo.storage_node 5555 &
NODE1_PID=$!
echo "Node 1 (port 5555) started with PID $NODE1_PID"
sleep 1

# Start node 2
python3 -m src.dynamo.storage_node 5556 &
NODE2_PID=$!
echo "Node 2 (port 5556) started with PID $NODE2_PID"
sleep 1

# Start node 3
python3 -m src.dynamo.storage_node 5557 &
NODE3_PID=$!
echo "Node 3 (port 5557) started with PID $NODE3_PID"
sleep 1

# --- Start Proxies ---

# Start proxy 1
python3 -m src.proxy.load_balancer 6000 &
PROXY1_PID=$!
echo "Proxy 1 (port 6000) started with PID $PROXY1_PID"
sleep 1

# Start proxy 2
python3 -m src.proxy.load_balancer 6001 &
PROXY2_PID=$!
echo "Proxy 2 (port 6001) started with PID $PROXY2_PID"
sleep 1

echo ""
echo "✓ Cluster ready!"
echo "  Storage Nodes: 5555, 5556, 5557"
echo "  Proxies (Client Connects Here): 6000, 6001"
echo ""
echo "Press Ctrl+C to stop all nodes"

# Cleanup function
cleanup() {
    echo "\nStopping all nodes and proxies..."
    # Kill the specific PIDs we started
    kill -9 $NODE1_PID $NODE2_PID $NODE3_PID $PROXY1_PID $PROXY2_PID 2>/dev/null
    # Catch-all to ensure everything is dead
    pkill -9 -f "storage_node.py" 2>/dev/null
    pkill -9 -f "load_balancer.py" 2>/dev/null
    
    exit 0
}

# Trap signals and run cleanup
trap cleanup SIGINT SIGTERM

# Infinite loop to keep the script running even if a node dies
while true; do
    sleep 1
done