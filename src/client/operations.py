import json
import uuid
from datetime import datetime
from .database import Database
from src.crdts.awmap import AWMap
from src.crdts.item_crdt import ItemCRDT

class ShoppingListOperations:
    def __init__(self, db_path='shopping_lists.db'):
        self.db = Database(db_path)
        self.node_id = str(uuid.uuid4())

    # Internal Helper Functions

    def _get_map(self, conn, list_id: str) -> AWMap:
        """
        Loads the AWMap state from the DB into memory
        """
        cursor = conn.execute('SELECT items_awmap_state FROM lists WHERE list_id = ?', (list_id,))
        row = cursor.fetchone()
        if not row:
            raise ValueError(f"List with id {list_id} not found")
        
        state_json = row['items_awmap_state']
        try:
            state_dict = json.loads(state_json)
        except json.JSONDecodeError:
            state_dict = {} # Empty state if JSON is invalid

        return AWMap.from_dict(state_dict, self.node_id, ItemCRDT)
    
    def _save_map(self, conn, list_id: str, map_obj: AWMap):
        """
        Saves the AWMap state from memory back to the DB
        """
        now = datetime.now().isoformat()
        state_json = json.dumps(map_obj.to_dict())
        conn.execute(
            'UPDATE lists SET items_awmap_state = ?, last_modified = ? WHERE list_id = ?',
            (state_json, now, list_id)
        )

    # List Operations
    
    def create_list(self, name):
        list_id = str(uuid.uuid4())
        now = datetime.now().isoformat()
        
        empty_map_state = json.dumps(AWMap(self.node_id).to_dict())
        
        with self.db.get_connection() as conn:
            conn.execute(
                'INSERT INTO lists (list_id, name, items_awmap_state, created_at, last_modified) VALUES (?, ?, ?, ?, ?)',
                (list_id, name, empty_map_state, now, now)
            )
        
        return list_id
    
    def get_list(self, list_id):
        with self.db.get_connection() as conn:
            cursor = conn.execute('SELECT * FROM lists WHERE list_id = ?', (list_id,))
            return cursor.fetchone()
    
    def get_all_lists(self):
        with self.db.get_connection() as conn:
            cursor = conn.execute('SELECT * FROM lists ORDER BY last_modified DESC')
            return cursor.fetchall()
        
    def delete_list(self, list_id):
        with self.db.get_connection() as conn:
            conn.execute('DELETE FROM lists WHERE list_id = ?', (list_id,))
    
    # Item Operations

    def add_item(self, list_id, name, target_quantity=1):
        item_id = str(uuid.uuid4())
        new_item_crdt = ItemCRDT(self.node_id, name, target_quantity=target_quantity)
        
        with self.db.get_connection() as conn:
            map_obj = self._get_map(conn, list_id)
            map_obj.add(item_id, new_item_crdt)
            self._save_map(conn, list_id, map_obj)
        
        return item_id
    
    def get_items(self, list_id):
        """
        Gets all living items from the AWMap
        """
        with self.db.get_connection() as conn:
            map_obj = self._get_map(conn, list_id)
        
        items_list = []

        for item_id in map_obj.data.keys():
            item_crdt = map_obj.get(item_id) # Merges all living dots
            
            if item_crdt:
                items_list.append({
                    "item_id": item_id,
                    "list_id": list_id,
                    "name": item_crdt.name.get(),
                    "is_checked": item_crdt.is_checked.get(),
                    "target_quantity": item_crdt.target_quantity.get(),
                    "acquired_quantity": item_crdt.acquired_quantity.value(),
                })
        
        items_list.sort(key=lambda x: x['name'])
        return items_list
    
    def update_item_acquired_quantity(self, list_id: str, item_id: str, new_value: int):
        with self.db.get_connection() as conn:
            map_obj = self._get_map(conn, list_id)
            item_crdt = map_obj.get(item_id)
            
            if not item_crdt:
                raise ValueError("Item not found")

            current_value = item_crdt.acquired_quantity.value()
            delta = new_value - current_value
            
            if delta > 0:
                item_crdt.acquired_quantity.increment(delta)
            elif delta < 0:
                item_crdt.acquired_quantity.decrement(abs(delta))
            
            map_obj.update(item_id, item_crdt)
            self._save_map(conn, list_id, map_obj)

    def update_item_target_quantity(self, list_id: str, item_id: str, target_quantity: int):
        with self.db.get_connection() as conn:
            map_obj = self._get_map(conn, list_id)
            item_crdt = map_obj.get(item_id)
            
            if not item_crdt:
                raise ValueError("Item not found")
            
            item_crdt.target_quantity.set(target_quantity)
            
            map_obj.update(item_id, item_crdt)
            self._save_map(conn, list_id, map_obj)

    def toggle_item_checked(self, list_id: str, item_id: str):
        with self.db.get_connection() as conn:
            map_obj = self._get_map(conn, list_id)
            item_crdt = map_obj.get(item_id)
            
            if not item_crdt:
                raise ValueError("Item not found")
            
            new_value = not item_crdt.is_checked.get()
            item_crdt.is_checked.set(new_value)
            
            map_obj.update(item_id, item_crdt)
            self._save_map(conn, list_id, map_obj)
    
    def delete_item(self, list_id: str, item_id: str):
        with self.db.get_connection() as conn:
            map_obj = self._get_map(conn, list_id)
            
            if item_id not in map_obj.data:
                return
            
            map_obj.remove(item_id)
            self._save_map(conn, list_id, map_obj)

    # Sync Functions (State-Based)

    def import_list_snapshot(self, remote_list_data: dict):
        """
        Imports a remote list state and merges it with the local state
        """
        list_id = remote_list_data['list_id']
        
        with self.db.get_connection() as conn:
            cursor = conn.execute('SELECT * FROM lists WHERE list_id = ?', (list_id,))
            local_list_row = cursor.fetchone()

            if local_list_row is None:
                conn.execute(
                    '''INSERT INTO lists 
                       (list_id, name, created_at, last_modified) 
                       VALUES (?, ?, ?, ?)''',
                    (
                        remote_list_data["list_id"],
                        remote_list_data["name"],
                        remote_list_data["created_at"],
                        remote_list_data["last_modified"],
                    )
                )
            else:
                # In cases where the list name is changed
                local_list = dict(local_list_row)
                if remote_list_data['last_modified'] > local_list['last_modified']:
                    conn.execute(
                        'UPDATE lists SET name = ?, last_modified = ? WHERE list_id = ?',
                        (remote_list_data['name'], remote_list_data['last_modified'], list_id)
                    )

            try:
                local_map = self._get_map(conn, list_id)
            except ValueError:
                local_map = AWMap(self.node_id)
            
            remote_map_state = json.loads(remote_list_data.get('items_awmap_state', '{}'))
            remote_node_id = remote_map_state.get('node_id', 'remote_node')
            remote_map = AWMap.from_dict(remote_map_state, remote_node_id, ItemCRDT)

            local_map.merge(remote_map)

            self._save_map(conn, list_id, local_map)

    def get_list_snapshot(self, list_id: str) -> dict:
        """
        Gets the entire list row, including the AWMap state, to be sent to the server
        """
        lst = self.get_list(list_id)
        if not lst:
            raise ValueError("List not found")
        
        return dict(lst)
