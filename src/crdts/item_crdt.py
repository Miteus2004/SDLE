from .lww_register import LWWRegister
from .pn_counter import PNCounter

class ItemCRDT:
    def __init__(self, node_id, name: str, target_quantity: int = 1):
        self.node_id = node_id
        self.name = LWWRegister(node_id, name)
        self.is_checked = LWWRegister(node_id, False)
        self.target_quantity = LWWRegister(node_id, target_quantity)
        self.acquired_quantity = PNCounter(node_id)

    def merge(self, other_item_crdt: 'ItemCRDT'):
        self.name.merge(other_item_crdt.name)
        self.is_checked.merge(other_item_crdt.is_checked)
        self.target_quantity.merge(other_item_crdt.target_quantity)
        self.acquired_quantity.merge(other_item_crdt.acquired_quantity)

    def to_dict(self) -> dict:
        return {
            "name": self.name.to_dict(),
            "is_checked": self.is_checked.to_dict(),
            "target_quantity": self.target_quantity.to_dict(),
            "acquired_quantity": self.acquired_quantity.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'ItemCRDT':
        node_id = data["name"]["node_id"] 
        
        item = cls(node_id, "", 0)
        
        item.name = LWWRegister.from_dict(data["name"])
        item.is_checked = LWWRegister.from_dict(data["is_checked"])
        item.target_quantity = LWWRegister.from_dict(data["target_quantity"])
        item.acquired_quantity = PNCounter.from_dict(data["acquired_quantity"])
        
        return item
