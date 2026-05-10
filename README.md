# SDLE Assignment

SDLE Assignment of group T2G04.

Group members:

1. Miguel Guerrinha (up202205038@up.pt)
2. Miguel Mateus (up202206944@up.pt)
3. Rui Cruz (up202208011@up.pt)

## Requirements

- Python 3.x
- SQLite3 (usually comes pre-installed with Python)
- ZeroMQ (`python3 -m pip install pyzmq`)

## Installation

1. Clone the repository:
   ```bash
   git clone git@gitlab.up.pt:classes/sdle/2025/t2/g04.git
   ```
2. Install ZeroMQ (if not already installed):
   ```bash
   python3 -m pip install pyzmq
   ```

## Running the Application

### Dynamo Distributed Mode 

This mode uses a distributed Dynamo-style cluster with:
- **N=3**: Replication factor (data stored on 3 nodes)
- **R=2**: Read quorum (2 nodes must respond for reads)
- **W=2**: Write quorum (2 nodes must acknowledge writes)

#### Starting the Cluster

1. Navigate to the project directory:
   ```bash
   cd g04
   ```

2. Start the Dynamo cluster (Storage Nodes + Proxies) using the provided script:
   ```bash
   ./src/scripts/start_cluster.sh
   ```

   This will launch the complete infrastructure:
   - **Storage Layer:** 3 nodes on ports 5555, 5556, and 5557.
   - **Access Layer (Proxies):** 2 load balancers on ports 6000 and 6001.

   **Note:** If you get permission errors, make the script executable first:
   ```bash
   chmod +x ./src/scripts/start_cluster.sh
   ```

3. The cluster will display:
   ```
   ✓ Cluster ready!
   Storage Nodes: 5555, 5556, 5557
   Proxies (Client Connects Here): 6000, 6001
   ```

#### Start the Cluster Manager

4. In a new terminal, run the cluster manger to do things like kill and revive nodes and proxies. Also with the possiblity of adding more nodes. Activate it running:
   ```bash
   python3 -m src.client.system_manager
   ```
#### Starting Clients

5. In a new terminal, run the Dynamo client. You should provide a unique ID (e.g., 'A') to create a separate local database for this client instance:
   ```bash
   python3 -m src.client.cli_dynamo --id A
   ```

6. To simulate distributed collaboration, run a second client in a different terminal using a different ID:
   ```bash
   # Client A
   python3 -m src.client.cli_dynamo --id A

   # Client B (in another terminal)
   python3 -m src.client.cli_dynamo --id B
   ```
   
**Note:** If you run without the `--id` flag, it defaults to `shopping_lists.db`. Using distinct IDs is recommended to simulate real distinct users with separate devices.
