class Severity:
    """Enum class for the Vulnerability field 'severity'"""

    INFO = 0
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4

    LOOKUP = {
        "INFO":INFO,
        "LOW": LOW,
        "MEDIUM":MEDIUM,
        "HIGH": HIGH,
        "CRITICAL": CRITICAL
    }

class SeverityMT:
    """Enum class for the Vulnerability field 'severity_modification_type'"""

    NONE = "N"
    RECASTED = "R"
    ACCEPTED = "A"

    LOOKUP = {
        "NONE": NONE,
        "RECASTED": RECASTED,
        "ACCEPTED": ACCEPTED
    }


class State:
    """Enum class for the Vulnerability field 'state'"""

    OPEN = "O"
    REOPENED = "R"
    FIXED = "F"

    LOOKUP = {
        "OPEN": OPEN,
        "REOPENED": REOPENED,
        "FIXED": FIXED
    }

class AssetSource:
    VULN_MANAGEMENT = 0
    CLOUD_SECURITY = 1
    ADMIN = 2
    UNKNOWN = 3
