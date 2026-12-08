
import logging

import cloudinary.uploader
from PIL import Image, UnidentifiedImageError
from rest_framework.exceptions import ValidationError, APIException

from .models import ReviewImage

logger = logging.getLogger(__name__)

MAX_IMAGES = 3
MAX_IMAGE_SIZE = 2 * 1024 * 1024

ALLOWED_FORMATS = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}


class ImageUploadError(APIException):
    status_code = 502
    default_detail = "Failed to upload photos. Please try again."
    default_code = "image_upload_failed"


def validate_images(images, existing_count=0):
    if images and existing_count + len(images) > MAX_IMAGES:
        raise ValidationError({
            "images": "A review can contain up to 3 photos."
        })

    for image in images:
        if image.size > MAX_IMAGE_SIZE:
            raise ValidationError({
                "images": "Each photo must not exceed 2MB."
            })

        try:
            with Image.open(image) as photo:
                if (
                    photo.format not in ALLOWED_FORMATS
                    or image.content_type
                    != ALLOWED_FORMATS[photo.format]
                ):
                    raise ValidationError({
                        "images": "Only JPG, PNG, and WebP are allowed."
                    })

                photo.verify()

        except (
            UnidentifiedImageError,
            OSError,
            ValueError,
            SyntaxError,
            Image.DecompressionBombError,
        ):
            raise ValidationError({
                "images": "Invalid or corrupted image file."
            })

        finally:
            image.seek(0)


def upload_images(review, images, uploaded_ids):
    for image in images:
        try:
            result = cloudinary.uploader.upload(
                image,
                resource_type="image",
            )

            uploaded_ids.append(result["public_id"])
            image_url = result["secure_url"]

        except Exception as exc:
            logger.exception("Review photo upload failed.")
            raise ImageUploadError() from exc

        ReviewImage.objects.create(
            review=review,
            image=image_url,
            public_id=result["public_id"],
        )


def cleanup_uploaded_images(public_ids):
    for public_id in public_ids:
        try:
            cloudinary.uploader.destroy(public_id)
        except Exception:
            logger.exception("Review photo cleanup failed.")

def delete_cloudinary_images(public_ids):
    for public_id in public_ids:
        if not public_id:
            continue

        try:
            cloudinary.uploader.destroy(
                public_id,
                resource_type="image",
                invalidate=True,
            )
        except Exception:
            logger.exception(
                "Failed to delete Cloudinary photo: %s",
                public_id,
            )