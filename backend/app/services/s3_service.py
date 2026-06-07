"""
AWS S3 service — upload and retrieve resume files.

boto3 is synchronous. Every blocking call is wrapped in asyncio.to_thread()
so the FastAPI event loop is never blocked. A fresh boto3 client is created
per call — this is the correct thread-safe pattern (no shared state).
"""

import asyncio
import logging

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.config import settings

logger = logging.getLogger(__name__)


def _get_s3_client():
    """Create a boto3 S3 client. Called inside threads — one per call is intentional."""
    return boto3.client(
        "s3",
        region_name=settings.AWS_REGION,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID or None,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY or None,
    )


async def upload_file(
    file_bytes: bytes,
    s3_key: str,
    content_type: str = "application/pdf",
) -> str:
    """
    Upload bytes to S3 and return the S3 key on success.

    Args:
        file_bytes: Raw file content.
        s3_key: Destination key in the configured S3 bucket.
        content_type: MIME type for the stored object.

    Returns:
        The s3_key that was uploaded.

    Raises:
        S3UploadError: if the upload fails for any reason.
    """

    def _upload() -> str:
        client = _get_s3_client()
        client.put_object(
            Bucket=settings.AWS_S3_BUCKET,
            Key=s3_key,
            Body=file_bytes,
            ContentType=content_type,
        )
        return s3_key

    try:
        return await asyncio.to_thread(_upload)
    except (BotoCoreError, ClientError) as exc:
        logger.error("S3 upload failed for key %s: %s", s3_key, exc)
        raise S3UploadError(f"Failed to upload file to S3: {exc}") from exc


async def download_file(s3_key: str) -> bytes:
    """
    Download an object from S3 and return its raw bytes.

    Raises:
        S3DownloadError: if the download fails for any reason.
    """

    def _download() -> bytes:
        client = _get_s3_client()
        response = client.get_object(Bucket=settings.AWS_S3_BUCKET, Key=s3_key)
        return response["Body"].read()

    try:
        return await asyncio.to_thread(_download)
    except (BotoCoreError, ClientError) as exc:
        logger.error("S3 download failed for key %s: %s", s3_key, exc)
        raise S3DownloadError(f"Failed to download file from S3: {exc}") from exc


class S3UploadError(Exception):
    """Raised when an S3 upload operation fails."""


class S3DownloadError(Exception):
    """Raised when an S3 download operation fails."""
