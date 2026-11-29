from rest_framework.exceptions import APIException, PermissionDenied


class DuplicateReview(Exception):
    """Raised when the user already has a review for this product."""


class ReviewNotAllowed(PermissionDenied):
    def __init__(self):
        super().__init__(
            detail={
                "code": "review_not_allowed",
                "detail": "A delivered order containing this product is required.",
            }
        )


class ReviewMediaLimit(APIException):
    status_code = 400

    def __init__(self):
        super().__init__(
            detail={
                "code": "review_media_limit",
                "detail": "A review can include at most 5 photos and 1 video.",
            }
        )
