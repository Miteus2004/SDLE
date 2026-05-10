import os
import argparse
from src.client.operations import ShoppingListOperations
from src.client.dynamo_client import DynamoClient

class ShoppingListCLI:
    def __init__(self, db_path='shopping_lists.db', proxy_ports=None, client_id="Client"):
        """
        Initialize CLI with local operations AND Dynamo client
        db_path: Local database for offline work
        proxy_ports: List of Dynamo proxy ports (default: [6000, 6001])
        """
        self.ops = ShoppingListOperations(db_path)
        
        if proxy_ports is None:
            proxy_ports = [6000, 6001]
        self.dynamo = DynamoClient(proxy_ports, client_id=client_id)
        
        print(f"  Local DB: {db_path}")
        print(f"  Connected to Proxies: {proxy_ports}")
    
    def clear_screen(self):
        os.system('clear' if os.name == 'posix' else 'cls')

    # Helper Sync Functions

    def _sync_list_to_cluster(self, list_id: str, operation_name: str = "change"):
        """
        Push local list state to Dynamo cluster
        """
        print(f"Syncing {operation_name} to cluster...")
        try:
            list_data = self.ops.get_list_snapshot(list_id)
            
            # Write to cluster
            resp = self.dynamo.put_list(list_id, list_data)
            
            if resp.get("status") == "ok":
                replicas = resp.get('replicas', '?')
                hints = resp.get('hints', 0)
                
                if hints > 0:
                    print(f"  Synced with {replicas} replicas (+{hints} hints)")
                else:
                    print(f"  Synced with {replicas} replicas")
            else:
                print(f"  Cluster rejected sync: {resp.get('reason')}")

        except Exception as e:
            print(f"  Error syncing to cluster: {e}")

    def _pull_list_from_cluster(self, list_id: str):
        """
        Pull list state from Dynamo cluster and merge locally
        """
        print("\n--- Syncing from Cluster (Pull) ---")
        try:
            resp = self.dynamo.get_list(list_id)
            
            if resp.get("status") != "ok":
                print(f"\n  Failed to fetch: {resp.get('reason')}")
            else:
                # The cluster returns reconciled version
                versions = resp.get('versions', 1)
                print(f"  Reconciled {versions} version(s)")
                
                list_data = resp["list_data"]
                self.ops.import_list_snapshot(list_data)
                print(f"\n  List state merged from cluster")

        except Exception as e:
            print(f"\n  Error syncing from cluster: {e}")

    # Display Functions

    def display_menu(self):
        print("\n" + "="*50)
        print("    SHOPPING LIST MANAGER ")
        print("="*50)
        print("1. View all lists")
        print("2. Create new list")
        print("3. Import List from Cluster")
        print("4. Open a list")
        print("5. Delete a list (local only)")
        print("6. Show cluster health")
        print("7. Exit")
        print("="*50)
    
    def show_cluster_health(self):
        self.clear_screen()
        print("\n=== CLUSTER ACCESS HEALTH ===\n")
        
        health = self.dynamo.get_cluster_health()
        
        print(f"  Status: {health['status'].upper()}")
        print(f"  Proxies Online: {health.get('proxies_online', [])}")
        print(f"  Proxies Offline: {health.get('proxies_offline', [])}")
        
        input("\nPress Enter to continue...")
    
    def view_all_lists(self):
        self.clear_screen()
        print("\n=== ALL SHOPPING LISTS ===\n")
        lists = self.ops.get_all_lists()
        
        if not lists:
            print("No shopping lists found.")
        else:
            for i, lst in enumerate(lists, 1):
                items = self.ops.get_items(lst['list_id'])
                print(f"{i}. {lst['name']} ({len(items)} items)")
                print(f"   ID: {lst['list_id']}")
                print(f"   Last modified: {lst['last_modified']}\n")
        
        input("\nPress Enter to continue...")

    def view_all_items(self, items):
        if not items:
            print("No items in this list.\n")
        else:
            print(f"{'#':<4} {'Item':<25} {'Status':<10} {'Qty':<10}")
            print("-" * 55)
            for i, item in enumerate(items, 1):
                status = "✓ Checked" if item['is_checked'] else "○ Unchecked"
                qty = f"{item['acquired_quantity']}/{item['target_quantity']}"
                print(f"{i:<4} {item['name']:<25} {status:<10} {qty:<10}")
            print()

    # List Functions

    def create_list(self):
        self.clear_screen()
        print("\n=== CREATE NEW LIST ===\n")
        name = input("Enter list name: ").strip()
        
        if name:
            list_id = self.ops.create_list(name)
            print(f"\n  List '{name}' created locally!")
            print(f"  List ID: {list_id}")

            # Sync to cluster (with replication)
            self._sync_list_to_cluster(list_id, "new list")

            # Check cluster health to inform user
            health = self.dynamo.get_cluster_health()
            if not health['proxies_online']:
                print("\n  Warning: Cluster unreachable. List is local-only for now.")

            elif health['status'] == 'degraded':
                print("\n  Note: Cluster is degraded (some proxies down), but sync likely succeeded.")
                
        else:
            print("\n  List name cannot be empty.")
        
        input("\nPress Enter to continue...")

    def import_list_from_cluster(self):
        self.clear_screen()
        print("\n=== IMPORT LIST FROM CLUSTER ===\n")
        list_id = input("Enter list ID: ").strip()

        if not list_id:
            print("\n  List ID cannot be empty.")
            input("\nPress Enter to continue...")
            return

        self._pull_list_from_cluster(list_id)
        input("\nPress Enter to continue...")
        
    def manage_list(self, list_id):
        while True:
            self.clear_screen()
            lst = self.ops.get_list(list_id)
            
            if not lst:
                print("List not found!")
                input("\nPress Enter to continue...")
                return
            
            print(f"\n=== {lst['name'].upper()} ===\n")

            items = self.ops.get_items(list_id)
            
            self.view_all_items(items)
            
            print("Actions:")
            print("1. Add item")
            print("2. Check/Uncheck item")
            print("3. Update item acquired quantity")
            print("4. Update item target quantity")
            print("5. Delete item")
            print("6. Sync with Cluster (Pull)")
            print("7. Back to main menu")
            
            choice = input("\nSelect action: ").strip()
            
            if choice == '1':
                self.add_item(list_id)
            elif choice == '2':
                self.toggle_item(list_id, items)
            elif choice == '3':
                self.update_acquired_quantity(list_id, items)
            elif choice == '4':
                self.update_target_quantity(list_id, items)
            elif choice == '5':
                self.delete_item(list_id, items)
            elif choice == '6':
                self._pull_list_from_cluster(list_id)
                input("\nPress Enter to continue...")
            elif choice == '7':
                break
    
    # Item Functions

    def add_item(self, list_id):
        print("\n--- Add Item ---")
        name = input("Item name: ").strip()
        
        if not name:
            print("\n  Item name cannot be empty.")
            input("\nPress Enter to continue...")
            return
        
        try:
            target_qty = int(input("Target quantity (default 1): ") or "1")
            
            self.ops.add_item(list_id, name, target_qty)
            print(f"\n  '{name}' added locally!")

            self._sync_list_to_cluster(list_id, "add item")

        except ValueError:
            print("\n  Invalid quantity.")
        
        input("\nPress Enter to continue...")
    
    def toggle_item(self, list_id, items):
        if not items:
            print("\n  No items to toggle.")
            input("\nPress Enter to continue...")
            return
        
        print("\n--- Check/Uncheck Item ---")
        try:
            item_num = int(input("Enter item number: "))
            if 1 <= item_num <= len(items):
                item = items[item_num - 1]
                
                self.ops.toggle_item_checked(list_id, item['item_id'])
                print(f"\n  Item status updated!")

                self._sync_list_to_cluster(list_id, "item check")

            else:
                print("\n  Invalid item number.")
        except ValueError:
            print("\n  Invalid input.")
        
        input("\nPress Enter to continue...")
    
    def update_acquired_quantity(self, list_id, items):
        if not items:
            print("\n  No items to update.")
            input("\nPress Enter to continue...")
            return
        
        print("\n--- Update Acquired Quantity ---")
        try:
            item_num = int(input("Enter item number: "))
            if 1 <= item_num <= len(items):
                item = items[item_num - 1]
                new_qty = int(input(f"New acquired quantity (current: {item['acquired_quantity']}): "))
                
                self.ops.update_item_acquired_quantity(list_id, item['item_id'], new_qty)
                print(f"\n  Quantity updated!")

                self._sync_list_to_cluster(list_id, "quantity update")

            else:
                print("\n  Invalid item number.")
        except ValueError:
            print("\n  Invalid input.")
        
        input("\nPress Enter to continue...")

    def update_target_quantity(self, list_id, items):
        if not items:
            print("\n  No items to update.")
            input("\nPress Enter to continue...")
            return
        
        print("\n--- Update Target Quantity ---")
        try:
            item_num = int(input("Enter item number: "))
            if 1 <= item_num <= len(items):
                item = items[item_num - 1]
                new_qty = int(input(f"New target quantity (current: {item['target_quantity']}): "))
                
                self.ops.update_item_target_quantity(list_id, item['item_id'], new_qty)
                print(f"\n  Quantity updated!")

                self._sync_list_to_cluster(list_id, "target update")
            else:
                print("\n  Invalid item number.")
        except ValueError:
            print("\n  Invalid input.")
        
        input("\nPress Enter to continue...")

    def delete_item(self, list_id, items):
        if not items:
            print("\n  No items to delete.")
            input("\nPress Enter to continue...")
            return
        
        print("\n--- Delete Item ---")
        try:
            item_num = int(input("Enter item number: "))
            if 1 <= item_num <= len(items):
                item = items[item_num - 1]
                confirm = input(f"Delete '{item['name']}'? (y/n): ").lower()
                if confirm == 'y':
                    self.ops.delete_item(list_id, item['item_id'])
                    print(f"\n  Item deleted!")
                    
                    self._sync_list_to_cluster(list_id, "delete item")
            else:
                print("\n  Invalid item number.")
        except ValueError:
            print("\n  Invalid input.")
        
        input("\nPress Enter to continue...")

    def open_list(self):
        self.clear_screen()
        print("\n=== OPEN LIST ===\n")
        lists = self.ops.get_all_lists()
        
        if not lists:
            print("No lists available.")
            input("\nPress Enter to continue...")
            return
        
        for i, lst in enumerate(lists, 1):
            print(f"{i}. {lst['name']}")
        
        try:
            choice = int(input("\nSelect list number: "))
            if 1 <= choice <= len(lists):
                self.manage_list(lists[choice - 1]['list_id'])
            else:
                print("\n  Invalid list number.")
                input("\nPress Enter to continue...")
        except ValueError:
            print("\n  Invalid input.")
            input("\nPress Enter to continue...")
    
    def delete_list(self):
        self.clear_screen()
        print("\n=== DELETE LIST ===\n")
        lists = self.ops.get_all_lists()
        
        if not lists:
            print("No lists available.")
            input("\nPress Enter to continue...")
            return
        
        for i, lst in enumerate(lists, 1):
            print(f"{i}. {lst['name']}")
        
        try:
            choice = int(input("\nSelect list number to delete: "))
            if 1 <= choice <= len(lists):
                lst = lists[choice - 1]
                confirm = input(f"Delete '{lst['name']}'? (y/n): ").lower()
                if confirm == 'y':
                    self.ops.delete_list(lst['list_id'])
                    print(f"\n  List deleted locally!")
            else:
                print("\n  Invalid list number.")
        except ValueError:
            print("\n  Invalid input.")
        
        input("\nPress Enter to continue...")
    
    def run(self):
        while True:
            self.clear_screen()
            self.display_menu()
            
            choice = input("\nEnter your choice: ").strip()
            
            if choice == '1':
                self.view_all_lists()
            elif choice == '2':
                self.create_list()
            elif choice == '3':
                self.import_list_from_cluster()
            elif choice == '4':
                self.open_list()
            elif choice == '5':
                self.delete_list()
            elif choice == '6':
                self.show_cluster_health()
            elif choice == '7':
                print("\nGoodbye!")
                self.dynamo.close()
                break
            else:
                print("\n✗ Invalid choice. Please try again.")
                input("\nPress Enter to continue...")

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description="Shopping List Dynamo Client")
    parser.add_argument("--id", type=str, default=None, help="Client ID (e.g., A, B) to separate local DBs")
    args = parser.parse_args()

    if args.id:
        client_id = f"Client-{args.id}"
        db_path = f"shopping_lists_{args.id}.db"
        print(f"Starting Client {args.id} (DB: {db_path})")
    else:
        client_id = "Client-Default"
        db_path = "shopping_lists.db"
        print(f"Starting Default Client (DB: {db_path})")

    cli = ShoppingListCLI(db_path=db_path, client_id=client_id)
    cli.run()
