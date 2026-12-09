import logging
import requests
import json
import time
from datetime import timedelta, timezone, datetime

from django.utils.timezone import localtime as now
from django.conf import settings
from assets.utils import get_with_retry, post_with_retry

LOGGER = logging.getLogger("assets")


def get_tenable_key_string() -> str:
    """
    Returns an auth key string used for tenable api requests
    """
    access_key = settings.TENABLE_ACCESS_KEY
    secret_key = settings.TENABLE_SECRET_KEY
    if not access_key or not secret_key:
        raise Exception("TENABLE_ACCESS_KEY and TENABLE_SECRET_KEY must both be set.")
    return f"accessKey={access_key};secretKey={secret_key}"

def get_tenable_cloud_security_secret() -> str:
    """
    Returns the secret required for cloud security api operations in tenable.
    """
    api_key = settings.TENABLE_CLOUD_SECURITY_SECRET
    if not api_key:
        raise Exception("TENABLE_CLOUD_SECURITY_SECRET must be set")
    return api_key

class TenableExporter:
    """
    Provides a class for handling tenable export web requests.
    """

    def __init__(
        self,
        logging_name: str,
        base_url: str,
        export_payload: dict,
        export_headers: dict | None = None,
        check_headers: dict | None = None,
        download_headers: dict | None = None,
        alt_export_url: str | None = None,
    ) -> None:
        self.logging_name = logging_name  # Mandatory for logs
        self.base_url = base_url  # Mandatory
        self.export_payload = export_payload  # Mandatory
        self.alt_export_url = alt_export_url  # Optional
        self.export_headers = self.headers_with_api_key(
            export_headers if export_headers else {"accept": "application/json", "content-type": "application/json"}
        )
        self.check_headers = self.headers_with_api_key(check_headers if check_headers else {"accept": "application/json"})
        self.download_headers = self.headers_with_api_key(download_headers if download_headers else {"accept": "application/json"})

    def headers_with_api_key(self, headers) -> dict:
        return {**headers, "X-ApiKeys": get_tenable_key_string()}

    def initiate_export(self, retries: int = 0) -> dict | None:
        """
        Queries the Tenable Nessus endpoint to initate an export of all recorded assets, and returns the export uuid.
        If an automatic_retries number is specified, any 429 errors will automatically retry that many times.
        """
        url = self.alt_export_url if self.alt_export_url else self.base_url
        response = post_with_retry(url=url, headers=self.export_headers, payload=self.export_payload, retries=3)

        return json.loads(response.content)

    def check_status(self, export_uuid: str, retries: int = 3) -> dict | None:
        url = f"{self.base_url}/{export_uuid}/status"
        response = get_with_retry(url=url, headers=self.check_headers, retries=retries)

        return json.loads(response.content)

    def download_export_chunk(self, export_uuid: str, chunk_id: int, retries: int = 3) -> list | None:
        """
        Queries the Tenable Nessus endpoint to retrieve a chunk of the asset export.
        Returns a list of dicts representing the assets.
        """
        url = f"{self.base_url}/{export_uuid}/chunks/{chunk_id}"

        response = get_with_retry(url=url, headers=self.download_headers, retries=retries)

        # Allows for json and octet formatting methods.
        if "json" in self.download_headers["accept"]:
            return json.loads(response.content)
        elif "octet" in self.download_headers["accept"]:
            return json.loads(response.text)


def tenable_export_assets() -> list:
    """
    Initiates a Tenable asset export and downloads the result once the export is complete.
    """
    return tenable_export(
        # Pass through a TenableExporter populated for the asset endpoints
        TenableExporter(
            logging_name="Assets and Web Apps",
            base_url="https://cloud.tenable.com/assets/export",
            alt_export_url="https://cloud.tenable.com/assets/v2/export",
            export_payload={
                "include_resource_tags": True,
                "include_open_ports": False,
                "chunk_size": 1000,
                "filters": {
                    "types": ["host", "webapp"],
                },
            },
        )
    )


def tenable_export_vulns() -> list:
    """
    Initiates a Tenable vulnerability export and downloads the result once the export is complete.
    """
    return tenable_export(
        # Pass through a TenableExporter populated for the vulnerability endpoints
        TenableExporter(
            logging_name="Asset Vulns",
            base_url="https://cloud.tenable.com/vulns/export",
            export_payload={
                "include_unlicensed": True,
                "num_assets": 1000,
                "include_software_vulns": False,
                "filters": {
                    "since": int((now() - timedelta(days=30)).timestamp()),  # seen or fixed within 30 days
                    "severity": ["low", "medium", "high", "critical"],  # filters out info level vulns
                    "state": ["OPEN", "REOPENED", "FIXED"],  # forces tenable to return fixed vulns
                },
            },
            download_headers={"accept": "application/octet-stream", "X-ApiKeys": get_tenable_key_string()},
        )
    )


def tenable_export_web_app_vulns() -> list:
    """
    Initiates a Tenable web app vulnerability export and downloads the result once the export is complete.
    """
    return tenable_export(
        # Pass through a TenableExporter populated for the vulnerability endpoints
        TenableExporter(
            logging_name="Web App Vulns",
            base_url="https://cloud.tenable.com/was/v1/export/vulns",
            export_payload={
                "include_unlicensed": True,
                "num_assets": 1000,
                "filters": {
                    "since": int((now() - timedelta(days=30)).timestamp()),  # seen or fixed within 30 days
                    "severity": ["low", "medium", "high", "critical"],  # filters out info level vulns
                    "state": ["OPEN", "REOPENED", "FIXED"],  # forces tenable to return fixed vulns
                },
            },
            download_headers={"accept": "application/octet-stream", "X-ApiKeys": get_tenable_key_string()},
        )
    )


def tenable_export(exporter: TenableExporter) -> list:
    """
    Queries the tenable API using a TenableExporter, returning the results of the export as a list of dicts.
    """
    exports = []
    export_uuid = None
    chunks_available = []

    # Initiate tenable export
    try:
        response = exporter.initiate_export(retries=3)
        if response:
            export_uuid = response.get("export_uuid")
        LOGGER.info(f"Initiated {exporter.logging_name} export")
    except (requests.exceptions.HTTPError, requests.exceptions.RequestException) as exc:
        export_uuid = None
        LOGGER.warning(f"Failed to initiate {exporter.logging_name} export", exc_info=exc)

    # Checks export status until the export is completed, failed, or the check limit as run out.
    if export_uuid:
        LOGGER.info(f"Waiting for {exporter.logging_name} export to complete...")
        limit = settings.TENABLE_EXPORT_STATUS_CHECK_LIMIT
        for i in range(limit):
            try:
                # Attempt status check
                response = exporter.check_status(export_uuid=export_uuid, retries=3)
                # Retrieve status
                status = response.get("status") if response else None
                # Sleeps if export is still in process, else reports the result and exits the loop
                match status:
                    case "QUEUED" | "PROCESSING":  # Export still in process - Wait for <TENABLE_EXPORT_CHECK_DELAY> seconds
                        LOGGER.info(
                            f"Attempt [{i}/{limit}]: Export status [{status}] - Sleeping for {settings.TENABLE_EXPORT_CHECK_DELAY} seconds..."
                        )
                        time.sleep(settings.TENABLE_EXPORT_CHECK_DELAY)
                    case "FINISHED":  # Export finished
                        chunks_available = response.get("chunks_available", [])
                        LOGGER.info(
                            f"Attempt [{i}/{limit}]: Export status [{status}] - {len(chunks_available)} chunks available for download"
                        )
                        break
                    case "ERROR":  # Tenable ran into an error while exporting
                        LOGGER.warning(
                            f"Attempt [{i}/{limit}]: Export status [{status}] - ERROR: {response.get('reason', 'Unknown Error, response did not contain error message')}"
                        )
                        break
                    case "CANCELLED":  # Export was cancelled by admin - Likely rare to happen, but worth accounting for
                        LOGGER.warning(f"Attempt [{i}/{limit}]: Export status [{status}] - request cancelled by an administrator")
                        break
                    case _:  # initiate asset export returned empty
                        LOGGER.warning(f"Attempt [{i}/{limit}]: Failed to export - Empty return value from status check")
                        break
            except requests.exceptions.HTTPError as exc:
                LOGGER.warning(
                    f"Attempt [{i}/{limit}]: Failed to export {exporter.logging_name} - exception raised during status check", exc_info=exc
                )
                break

    # Downloads export chunks
    chunks_downloaded = 0
    if len(chunks_available) > 0:
        LOGGER.info(f"Downloading {len(chunks_available)} chunks...")
        for chunk_id in chunks_available:
            try:
                chunk = exporter.download_export_chunk(export_uuid=export_uuid, chunk_id=int(chunk_id), retries=3)
                if chunk:
                    exports.extend(chunk)
                    chunks_downloaded += 1
                    LOGGER.info(f"Downloaded chunk {chunk_id} - current export size {len(exports)}")
                else:
                    LOGGER.info(f"Failed to download chunk {chunk_id} - no data returned")
            except requests.exceptions.HTTPError as exc:
                LOGGER.warning(f"Failed to download chunk {chunk_id} - exception raised during status check", exc_info=exc)
                break

        LOGGER.info(
            f"""Download complete: Chunks downloaded - {chunks_downloaded}/{len(chunks_available)} | {exporter.logging_name} downloaded - {len(exports)}"""
        )

    return exports

def tenable_export_images() -> list[dict]:
    """
    Retrieves all ContainerImages as a list of dicts from the Tenable Cloud Security API.
    """
    url = "https://app.tenable.com/api/graph"
    headers = {
        "Authorization": f"Bearer {get_tenable_cloud_security_secret()}",
        "Content-Type": "application/json"
    }

    query = """query 
    {{ 
        Entities(
            first:{first},
            after: {after},
            filter: {{Types: [ContainerImage]}}
        ) 
        {{ 
            pageInfo {{
                hasNextPage
                endCursor
            }}
            nodes {{
                Name
                Type: __typename
                ... on ContainerImage {{
                    Id
                    RepositoryUri        
                    Digest
                    OperatingSystem
                    OperatingSystemType
                    Provider
                    CreationTime
                    SyncTime
                    VulnerabilityScanTime
                    Used
                    Labels
                    Tags {{
                        Key
                        Value
                    }}
                    ImageLabels {{
                        Key
                        Value
                    }}
                    ImageTags
                    VirtualMachines{{
                        Name
                    }}
                    Clusters{{
                        Name
                    }}
                    Repository {{
                        Id
                        Name
                    }}
                    Findings{{
                        Id
                        Severity
                        Status
                        SubStatus
                        Description
                        Remediation{
                            Console{{
                            Steps
                            }}
                        }}
                        Context
                        Labels
                        CreationTime
                        StatusUpdateTime
                    }}
                }}              
            }}
        }}
    }}"""

    return retrieve_graphql_nodes(url, headers, query, 100, "Entities")

def tenable_export_image_vulns() -> list[dict]:
    """
    Retrieves all ContainerImage vulns as a list of dicts from the Tenable Cloud Security API.
    """
    url = "https://app.tenable.com/api/graph"
    headers = {
        "Authorization": f"Bearer {get_tenable_cloud_security_secret()}",
        "Content-Type": "application/json"
    }

    query = """query 
    {{
        VulnerabilityInstances(
            first:1000,
            after: null,
            filter: {{
                ResourceTypes: [ContainerImage],
                VulnerabilitySeverities: [Low, Medium, High, Critical]
            }}
        ) 
        {{
            pageInfo {{
                hasNextPage
                endCursor
            }}
            nodes {{
                Type: __typename
                FirstScanTime
                Resolvable
                ResolutionTime
                Resolvable
                Resource{{
                    Name
                    Id
                    VulnerabilityScanTime
                }}
                Software{{
                    Name
                    Type
                    Version
                }}
                Vulnerability {{
                    Id
                    Names
                    Description
                    AttackVector
                    Severity
                    CvssScore
                    CvssSeverity
                    VprScore
                    VprSeverity
                    Exploitable
                    ExploitMaturity
                }}
            }}    
        }}
    }}"""
    return retrieve_graphql_nodes(url, headers, query, 1000, "VulnerabilityInstances")

def tenable_export_images() -> list[dict]:
    """
    Retrieves all ContainerImages as a list of dicts from the Tenable Cloud Security API.
    """
    url = "https://app.tenable.com/api/graph"
    headers = {
        "Authorization": f"Bearer {get_tenable_cloud_security_secret()}",
        "Content-Type": "application/json"
    }

    query = """query {{ 
        ContainerImages(
            first:{first},
            after: {after},
        ) 
        {{ 
            pageInfo {{
                hasNextPage
                endCursor
            }}
            nodes {{
                Name
                Type: __typename
                ... on ContainerImage {{
                    Id
                    RepositoryUri        
                    Digest
                    OperatingSystem
                    OperatingSystemType
                    Provider
                    CreationTime
                    SyncTime
                    VulnerabilityScanTime
                    Used
                    Labels
                    Tags {{
                        Key
                        Value
                    }}
                    ImageLabels {{
                        Key
                        Value
                    }}
                    ImageTags
                    VirtualMachines{{
                        Name
                    }}
                    Clusters{{
                        Name
                    }}
                    Repository {{
                        Id
                        Name
                    }}
                }}              
            }}
        }}
    }}"""

    return retrieve_graphql_nodes(url, headers, query, 100, "Entities")


def retrieve_graphql_nodes(url: str, headers: dict, query: str, first: int, node_type: str) -> list[dict]:
    """
    Retrieves graphql nodes associated with a graphql query. \n
    query_str must leave {first} and {after} available for use in pagination formatting.
    """
    after = "null"
    nodes = []
    LOGGER.info(f"Initiated Cloud Security {node_type} export")
    while True:
        # Add in pagination data
        query_str = query.format(first=first, after=after)
        # Retrieve nodes 
        data = post_with_retry(url=url, headers=headers, payload={"query":query_str}).json()
        nodes += data["data"][node_type].get("nodes",[])
        # Return nodes if no more pages, else get next page and repeat.
        if data["data"][node_type]["pageInfo"].get("hasNextPage",False):
            LOGGER.info(f"Next page found, downloading next {first} {node_type}")
            after = f'"{data["data"][node_type]["pageInfo"].get("endCursor")}"'
        else:
            LOGGER.info(f"Download complete: {node_type} downloaded - {len(nodes)}")
            return nodes