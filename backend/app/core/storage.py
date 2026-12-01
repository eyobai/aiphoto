"""S3-compatible object storage (MinIO locally). Objects are private; clients get presigned URLs."""

from functools import lru_cache
from typing import Any

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError

from app.core.config import get_settings


def _client(endpoint: str | None) -> Any:
    s = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=s.s3_region,
        aws_access_key_id=s.s3_access_key.get_secret_value() or None,
        aws_secret_access_key=s.s3_secret_key.get_secret_value() or None,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}, retries={"max_attempts": 3}),
    )


@lru_cache
def internal_client() -> Any:
    return _client(get_settings().s3_endpoint_url)


@lru_cache
def public_client() -> Any:
    """Signs URLs with the host phones can reach (signature covers the host)."""
    s = get_settings()
    return _client(s.s3_public_endpoint_url or s.s3_endpoint_url)


def ensure_bucket() -> None:
    bucket = get_settings().s3_bucket
    try:
        internal_client().head_bucket(Bucket=bucket)
    except ClientError:
        internal_client().create_bucket(Bucket=bucket)


def presign_put(key: str, content_type: str, ttl: int | None = None) -> str:
    s = get_settings()
    return public_client().generate_presigned_url(
        "put_object",
        Params={"Bucket": s.s3_bucket, "Key": key, "ContentType": content_type},
        ExpiresIn=ttl or s.presign_ttl_seconds,
    )


def presign_get(key: str, ttl: int | None = None) -> str:
    s = get_settings()
    return public_client().generate_presigned_url(
        "get_object", Params={"Bucket": s.s3_bucket, "Key": key}, ExpiresIn=ttl or s.presign_ttl_seconds
    )


def head(key: str) -> dict[str, Any] | None:
    try:
        return internal_client().head_object(Bucket=get_settings().s3_bucket, Key=key)
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
            return None
        raise


def put_bytes(key: str, data: bytes, content_type: str) -> None:
    internal_client().put_object(
        Bucket=get_settings().s3_bucket, Key=key, Body=data, ContentType=content_type
    )


def get_bytes(key: str) -> bytes:
    obj = internal_client().get_object(Bucket=get_settings().s3_bucket, Key=key)
    return obj["Body"].read()


def delete(key: str) -> None:
    internal_client().delete_object(Bucket=get_settings().s3_bucket, Key=key)


def set_browser_cors(origins: list[str]) -> None:
    """Browsers upload straight to storage (presigned PUT) and download results: allow the site's origins."""
    internal_client().put_bucket_cors(
        Bucket=get_settings().s3_bucket,
        CORSConfiguration={
            "CORSRules": [
                {
                    "AllowedOrigins": origins,
                    "AllowedMethods": ["GET", "PUT", "HEAD"],
                    "AllowedHeaders": ["Content-Type"],
                    "ExposeHeaders": ["ETag"],
                    "MaxAgeSeconds": 3600,
                }
            ]
        },
    )
