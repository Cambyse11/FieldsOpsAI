from enum import StrEnum


class EquipmentCategory(StrEnum):
    SENSOR = "SENSOR"  # geotechnical / structural monitoring sensors
    DAQ = "DAQ"  # data acquisition units (data loggers)
    POWER = "POWER"  # power supply systems
    COMMS = "COMMS"  # communication gateways
    ENVIRONMENTAL = "ENVIRONMENTAL"  # weather stations, noise monitors


class EquipmentStatus(StrEnum):
    OPERATIONAL = "OPERATIONAL"
    DEGRADED = "DEGRADED"
    OFFLINE = "OFFLINE"
    MAINTENANCE = "MAINTENANCE"
    DECOMMISSIONED = "DECOMMISSIONED"
