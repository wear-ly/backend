from pathlib import Path

IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
VIDEO_EXTENSIONS = {"mp4", "webm"}

IMAGE_MAX_BYTES = 8 * 1024 * 1024
VIDEO_MAX_BYTES = 30 * 1024 * 1024

MAX_PHOTOS = 5
MAX_VIDEOS = 1

ALLOWED_FILES_MESSAGE = "Allowed files: jpg, jpeg, png, webp, mp4, webm."
FILE_TOO_LARGE_MESSAGE = "File is too large."


def file_extension(filename):
    return Path(filename).suffix.lower().lstrip(".")


def review_media_upload_path(instance, filename):
    folder = "video" if instance.media_type == "video" else "image"
    return f"reviews/{instance.review_id}/{folder}/{filename}"
