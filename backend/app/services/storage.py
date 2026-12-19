"""Object storage abstraction: S3/MinIO when configured, local filesystem fallback."""
import hashlib
from pathlib import Path

from ..core.config import DATA, S3_ACCESS_KEY, S3_BUCKET, S3_ENDPOINT_URL, S3_REGION, S3_SECRET_KEY


class StorageBackend:
    def save_bytes(self, key: str, data: bytes) -> str:
        raise NotImplementedError

    def read_bytes(self, key: str) -> bytes:
        raise NotImplementedError

    def local_path(self, key: str) -> Path | None:
        return None

    def delete(self, key: str) -> None:
        raise NotImplementedError


class LocalStorageBackend(StorageBackend):
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        root_resolved = self.root.resolve()
        safe = key.lstrip("/\\").replace("..", "_")
        target = (root_resolved / safe).resolve()
        if not target.is_relative_to(root_resolved):
            raise ValueError("Invalid storage key path.")
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    def save_bytes(self, key: str, data: bytes) -> str:
        target = self._resolve(key)
        target.write_bytes(data)
        return key

    def read_bytes(self, key: str) -> bytes:
        return self._resolve(key).read_bytes()

    def local_path(self, key: str) -> Path | None:
        path = self._resolve(key)
        return path if path.is_file() else None

    def delete(self, key: str) -> None:
        path = self._resolve(key)
        path.unlink(missing_ok=True)


class S3StorageBackend(StorageBackend):
    def __init__(self):
        import boto3
        from botocore.config import Config

        kwargs = {"region_name": S3_REGION}
        if S3_ENDPOINT_URL:
            kwargs["endpoint_url"] = S3_ENDPOINT_URL
            kwargs["config"] = Config(s3={"addressing_style": "path"})
        if S3_ACCESS_KEY and S3_SECRET_KEY:
            kwargs["aws_access_key_id"] = S3_ACCESS_KEY
            kwargs["aws_secret_access_key"] = S3_SECRET_KEY
        self.client = boto3.client("s3", **kwargs)
        self.bucket = S3_BUCKET

    def save_bytes(self, key: str, data: bytes) -> str:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data)
        return key

    def read_bytes(self, key: str) -> bytes:
        resp = self.client.get_object(Bucket=self.bucket, Key=key)
        return resp["Body"].read()

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)


def get_storage() -> StorageBackend:
    if S3_BUCKET:
        return S3StorageBackend()
    return LocalStorageBackend(DATA / "uploads")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
