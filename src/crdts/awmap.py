from copy import deepcopy

class AWMap:
    def __init__(self, node_id):
        self.node_id = node_id
        self.data = {}  # item_id -> {dot: item_crdt}
        self.tombstones = {}  # item_id -> set of tombstoned dots
        self.context = {}  # node_id -> int (max dot number per node)

    def _new_dot(self):
        n = self.context.get(self.node_id, 0) + 1
        self.context[self.node_id] = n
        return f"{self.node_id}:{n}"

    def add(self, item_id, item_crdt):
        dot = self._new_dot()
        if item_id not in self.data:
            self.data[item_id] = {}
        self.data[item_id][dot] = deepcopy(item_crdt)
        
        # Remove tombstones for this key if any
        self.tombstones.pop(item_id, None)
        return dot

    def remove(self, item_id):
        # Remove: move all known dots for this item to tombstone
        if item_id in self.data:
            dots_now = set(self.data[item_id].keys())
            if dots_now:
                if item_id not in self.tombstones:
                    self.tombstones[item_id] = set()
                self.tombstones[item_id].update(dots_now)
            del self.data[item_id]
        return True

    def update(self, item_id, item_crdt):
        # This generates a new dot (a new causal update)
        return self.add(item_id, item_crdt)

    def get(self, item_id):
        if item_id in self.data:
            # Return the merged version (merge all living CRDTs)
            all_crdts = list(self.data[item_id].values())
            if all_crdts:
                merged = deepcopy(all_crdts[0])
                for crdt in all_crdts[1:]:
                    merged.merge(crdt)
                return merged
        return None

    def is_deleted(self, item_id):
        # True if all known dots are tombstoned
        if item_id in self.data:
            living_dots = set(self.data[item_id].keys())
            tombs = self.tombstones.get(item_id, set())
            return living_dots and living_dots.issubset(tombs)
        return False

    def merge(self, remote_map):
        # Merge contexts
        for node, num in remote_map.context.items():
            self.context[node] = max(self.context.get(node, 0), num)

        # Merge tombstones
        for k, tombs in remote_map.tombstones.items():
            if k not in self.tombstones:
                self.tombstones[k] = set()
            self.tombstones[k].update(tombs)

        # Merge data (dots/CRDTs)
        for k, dotvals in remote_map.data.items():
            if k not in self.data:
                self.data[k] = {}
            for dot, v in dotvals.items():
                if k in self.tombstones and dot in self.tombstones[k]:
                    continue  # Already tombstoned
                if dot not in self.data[k]:
                    self.data[k][dot] = deepcopy(v)
                else:
                    self.data[k][dot].merge(v)

        # Purge: remove dead items (all dots are tombstoned)
        for k in list(self.data.keys()):
            living = set(self.data[k].keys())
            tombs = self.tombstones.get(k, set())
            if living and living.issubset(tombs):
                del self.data[k]

    def to_dict(self):
        return {
            'data': {k: {d: v.to_dict() for d, v in dotvals.items()} for k, dotvals in self.data.items()},
            'tombstones': {k: list(v) for k, v in self.tombstones.items()},
            'context': dict(self.context),
            'node_id': self.node_id
        }

    @classmethod
    def from_dict(cls, state, node_id, crdt_class):
        obj = cls(node_id)
        obj.context = dict(state.get('context', {}))
        obj.tombstones = {k: set(v) for k, v in state.get('tombstones', {}).items()}
        for k, dotvals in state.get('data', {}).items():
            obj.data[k] = {}
            for dot, vraw in dotvals.items():
                obj.data[k][dot] = crdt_class.from_dict(vraw)
        return obj
