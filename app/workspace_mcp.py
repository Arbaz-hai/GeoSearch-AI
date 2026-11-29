"""Stdio MCP adapter for an already-running GeoSearch workspace."""

import os

import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("GeoSearch")


def call(method, path, payload=None):
    headers = {}
    if os.getenv("GEOSEARCH_SESSION_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GEOSEARCH_SESSION_TOKEN"]
    # Session and Drive credentials only go to the local GeoSearch service.
    port = int(os.getenv("GEOSEARCH_PORT", "7860"))
    with httpx.Client(
        base_url=f"http://127.0.0.1:{port}",
        headers=headers,
        timeout=180,
        trust_env=False,
    ) as client:
        r = client.request(method, path, json=payload)
        if r.is_error:
            raise ValueError(
                f"GeoSearch returned {r.status_code}. Check credentials and service status."
            )
        return r.json()


@mcp.tool()
def find_images(question: str, scene_id: str | None = None):
    """Search the local imagery library or ask a question about a specific scene."""
    return call(
        "POST", "/api/assistant/chat", {"question": question, "scene_id": scene_id}
    )


@mcp.tool()
def import_progress():
    """Read recent background import progress."""
    return call("GET", "/api/imports")


def access():
    if not os.getenv("GOOGLE_DRIVE_ACCESS_TOKEN"):
        raise ValueError(
            "Supply a short-lived Drive access token and Google GeoSearch session to enable Drive tools."
        )
    return os.environ["GOOGLE_DRIVE_ACCESS_TOKEN"]


@mcp.tool()
def import_drive_file(file_id: str):
    """Import a selected and authorized Google Drive file into the local library."""
    return call(
        "POST", "/api/google/import", {"file_id": file_id, "access_token": access()}
    )


@mcp.tool()
def export_to_drive(scene_id: str | None = None):
    """Write an image to Google Drive or export the catalog as a Google Sheet."""
    return call(
        "POST", "/api/google/export", {"scene_id": scene_id, "access_token": access()}
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")
