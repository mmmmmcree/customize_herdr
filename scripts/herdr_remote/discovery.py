"""Resolve paired, connected dflink nodes to their current numeric addresses."""

import ipaddress
import json
import re
import subprocess


NODE = re.compile(r"[0-9a-f]{16}")


def snapshot(exe):
    result = subprocess.run([exe, "status", "--json"], check=True, timeout=5,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    data = json.loads(result.stdout)
    if not isinstance(data, dict):
        raise ValueError("Invalid dflink status response.")
    # dflink may omit an empty peer list or serialize it as null.
    peers = data.get("peers")
    if peers is None:
        peers = []
    if not isinstance(peers, list):
        raise ValueError("Invalid dflink peer list.")
    for peer in peers:
        if not isinstance(peer, dict) or not isinstance(peer.get("node_id"), str):
            raise ValueError("Missing or invalid dflink node ID.")
        for field in ("name", "os", "state", "connected_addr", "last_ip"):
            if peer.get(field) is not None and not isinstance(peer[field], str):
                raise ValueError(f"Invalid dflink peer field: {field}.")
    return data.get("node_id"), peers


def find_peer(peers, selector, *, by_id=False):
    matches = [p for p in peers if p.get("node_id") == selector or
               (not by_id and (p.get("name") or "").casefold() == selector.casefold())]
    if len(matches) != 1 or not NODE.fullmatch(matches[0].get("node_id", "")):
        raise ValueError("Select exactly one paired dflink node by name or node_id.")
    return matches[0]


def select_peer(peers, selector, *, by_id=False):
    peer = find_peer(peers, selector, by_id=by_id)
    if peer.get("enabled") is not True or peer.get("state") != "connected":
        raise ValueError("dflink peer is offline. Waiting for dflink to reconnect.")
    # The active endpoint wins during the short interval before last_ip updates.
    # A DNS endpoint is only a label. Use the IP previously verified by dflink.
    host = (peer.get("connected_addr") or "").rpartition(":")[0]
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = ipaddress.ip_address(str(peer.get("last_ip", "")))
    if address.is_unspecified or address.is_multicast or address.is_loopback or "%" in str(address):
        raise ValueError("Invalid dflink peer address.")
    return peer["node_id"], str(address)
