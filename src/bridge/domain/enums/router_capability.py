from enum import StrEnum


class RouterCapability(StrEnum):
    READ_CONNECTED_DEVICES = "read_connected_devices"
    READ_NETWORK_METRICS = "read_network_metrics"
    READ_WIFI_NETWORKS = "read_wifi_networks"
