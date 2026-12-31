"""Network observations, inventory approval and events independent of router firmware."""

from dataclasses import asdict
from datetime import UTC, datetime

from bridge.application.ports.outbound.history_store import HistoryStore
from bridge.domain.models.network_device import NetworkDevice


class TrackNetwork:
    def __init__(self, store: HistoryStore, clock=None):
        self.store = store
        self.clock = clock or (lambda: datetime.now(UTC).isoformat())

    def record(self, router_id, devices=None, reachable=True, uptime=None, active_list=False):
        state = self.store.load(router_id)
        now = self.clock()
        events = []

        def event(kind, **details):
            events.append({"kind": kind, "at": now, **details})

        if "reachable" in state and state["reachable"] != reachable:
            event("router_online" if reachable else "router_offline")
        state["reachable"] = reachable
        state["checked_at"] = now
        state["stale"] = devices is None
        if devices is not None:
            state["collected_at"] = now
            previous_uptime = state.get("uptime")
            if uptime is not None and previous_uptime is not None and uptime < previous_uptime:
                event("uptime_reset")
            state["uptime"] = uptime
            known = state.setdefault("devices", {})
            baseline = not state.get("initialized")
            observed = set()
            for device in devices:
                mac = device.mac_address
                observed.add(mac)
                old = known.get(mac)
                active = device.active if device.active is not None else True if active_list else None
                presence = "present" if active is True else "absent" if active is False else "observed"
                if old is None:
                    event("baseline_client" if baseline else "new_client", mac=mac, name=device.name)
                else:
                    for field in ("ip_address", "name", "blocked", "reserved_ip_address"):
                        before, after = old.get(field), getattr(device, field)
                        if before is not None and after is not None and before != after:
                            event("changed_" + field, mac=mac, before=before, after=after)
                    if presence == "present" and old.get("presence") == "absent":
                        event("client_returned", mac=mac)
                    if presence == "absent" and old.get("presence") == "present":
                        event("client_left", mac=mac)
                known[mac] = {
                    **asdict(device),
                    "first_seen": old["first_seen"] if old else now,
                    "connected_since": (
                        old.get("connected_since", old["first_seen"])
                        if old and old.get("presence") == "present" and presence == "present"
                        else now
                        if presence == "present"
                        else None
                    ),
                    "last_seen": now if presence != "absent" else old.get("last_seen", now) if old else now,
                    "presence": presence,
                    "approved": old.get("approved", False) if old else False,
                }
            # Only a successful, authoritative active-client list can establish departure.
            for mac, old in known.items():
                if active_list and mac not in observed and old.get("presence") == "present":
                    old["presence"] = "absent"
                    event("client_left", mac=mac)
            state["initialized"] = True
            addresses = {}
            for device in known.values():
                if device.get("presence") == "present" and device.get("ip_address"):
                    addresses.setdefault(device["ip_address"], []).append(device["mac_address"])
            conflicts = sorted(address for address, macs in addresses.items() if len(macs) > 1)
            previous_conflicts = state.get("conflicts", [])
            for address in conflicts:
                if address not in previous_conflicts:
                    event("ip_conflict", ip=address)
            for address in previous_conflicts:
                if address not in conflicts:
                    event("ip_conflict_resolved", ip=address)
            state["conflicts"] = conflicts
            # Keep memory, disk snapshots and MQTT payloads bounded.
            state["devices"] = dict(sorted(known.items(), key=lambda row: row[1]["last_seen"], reverse=True)[:2000])
        self.store.save(router_id, state, events)
        return self.snapshot(router_id)

    def approve(self, router_id, mac, approved):
        if type(approved) is not bool or not isinstance(mac, str):
            raise ValueError("A aprovação exige MAC e estado booleano.")
        mac = NetworkDevice(mac).mac_address
        state = self.store.load(router_id)
        device = state.get("devices", {}).get(mac)
        if device is None:
            raise ValueError("O dispositivo ainda não foi observado neste roteador.")
        if device.get("approved") != approved:
            device["approved"] = approved
            self.store.save(
                router_id,
                state,
                [{"kind": "client_approved" if approved else "approval_removed", "mac": mac, "at": self.clock()}],
            )
        return self.snapshot(router_id)

    def audit(self, router_id, action, success):
        # Never persist command parameters, passwords, signatures or tokens.
        state = self.store.load(router_id)
        self.store.save(
            router_id, state, [{"kind": "command", "action": action, "success": success, "at": self.clock()}]
        )

    def snapshot(self, router_id):
        state = self.store.load(router_id)
        devices = sorted(state.get("devices", {}).values(), key=lambda row: row["last_seen"], reverse=True)
        return {
            "known_count": len(devices),
            "unapproved_count": sum(not device.get("approved", False) for device in devices),
            "checked_at": state.get("checked_at"),
            "collected_at": state.get("collected_at"),
            "stale": state.get("stale", True),
            "devices": devices[:300],
            "inventory_truncated": len(devices) > 300,
            "ip_conflicts": state.get("conflicts", []),
            "events": self.store.events(router_id),
        }
