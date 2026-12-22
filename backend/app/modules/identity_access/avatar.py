"""Проверка фотографии профиля и хранение обработанного изображения."""

import io
from pathlib import Path
from uuid import UUID, uuid4

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import get_settings

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000
AVATAR_SIZE = 512


class InvalidAvatarError(ValueError):
    pass


def prepare_avatar(data: bytes) -> bytes:
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise InvalidAvatarError("Размер изображения должен быть не больше 10 МБ.")
    try:
        with Image.open(io.BytesIO(data)) as source:
            if source.format not in {"JPEG", "PNG", "WEBP"}:
                raise InvalidAvatarError("Выберите изображение JPEG, PNG или WebP.")
            if source.width * source.height > MAX_IMAGE_PIXELS:
                raise InvalidAvatarError("Слишком большое разрешение изображения.")
            image = ImageOps.fit(
                ImageOps.exif_transpose(source).convert("RGB"), (AVATAR_SIZE, AVATAR_SIZE)
            )
            output = io.BytesIO()
            image.save(output, format="JPEG", quality=88, optimize=True)
            return output.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise InvalidAvatarError("Файл не является поддерживаемым изображением.") from exc


def _storage_root() -> Path:
    return Path(get_settings().avatar_storage_path).resolve()


def save_avatar(user_id: UUID, data: bytes) -> str:
    key = f"{user_id}/{uuid4()}.jpg"
    path = _storage_root() / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return key


def load_avatar(key: str) -> bytes:
    return (_storage_root() / key).read_bytes()


def delete_avatar(key: str) -> None:
    (_storage_root() / key).unlink(missing_ok=True)
