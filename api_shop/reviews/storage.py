from cloudinary_storage.storage import MediaCloudinaryStorage
from django.utils.deconstruct import deconstructible


@deconstructible
class ReviewMediaStorage(MediaCloudinaryStorage):
    """Uploads files whose path contains /video/ as Cloudinary videos.

    Photos stay images. The path comes from review_media_upload_path.
    """

    def _get_resource_type(self, name):
        normalized = name.replace("\\", "/").strip("/")
        if "/video/" in f"/{normalized}/":
            return "video"
        return "image"
