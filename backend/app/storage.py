"""S3-compatible object storage (a local stand-in in development, any S3 service in production)."""
import boto3
from botocore.client import Config
from botocore.exceptions import ClientError

from app.config import settings

_client = boto3.client(
    "s3",
    endpoint_url=settings.s3_endpoint_url or None,
    aws_access_key_id=settings.s3_access_key or None,
    aws_secret_access_key=settings.s3_secret_key or None,
    region_name=settings.s3_region,
    config=Config(signature_version="s3v4"),
)


# Download links are signed for the address the outside world uses (signing needs no network).
public_endpoint = settings.s3_public_endpoint_url or settings.s3_endpoint_url
_public_client = boto3.client(
    "s3",
    endpoint_url=public_endpoint or None,
    aws_access_key_id=settings.s3_access_key or None,
    aws_secret_access_key=settings.s3_secret_key or None,
    region_name=settings.s3_region,
    config=Config(signature_version="s3v4"),
)


def put(key: str, data: bytes, content_type: str, *, download_name: str | None = None) -> None:
    extra = {}
    if download_name:
        # Uploaded documents are always downloaded, never rendered in the browser.
        extra["ContentDisposition"] = f'attachment; filename="{download_name}"'
    _client.put_object(Bucket=settings.s3_bucket, Key=key, Body=data, ContentType=content_type, **extra)


def get(key: str) -> bytes:
    return _client.get_object(Bucket=settings.s3_bucket, Key=key)["Body"].read()


def url(key: str, seconds: int = 900) -> str:
    """Short-lived download link; objects are never public."""
    return _public_client.generate_presigned_url(
        "get_object", Params={"Bucket": settings.s3_bucket, "Key": key}, ExpiresIn=seconds
    )


def delete(key: str) -> None:
    _client.delete_object(Bucket=settings.s3_bucket, Key=key)


def ensure_bucket() -> None:
    """Development and tests only. In production the bucket is provisioned by the operator."""
    try:
        _client.head_bucket(Bucket=settings.s3_bucket)
    except ClientError:
        _client.create_bucket(Bucket=settings.s3_bucket)
