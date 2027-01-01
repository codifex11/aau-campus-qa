"""Safe media serving for Q&A diagram attachments (works when DEBUG=False, NFR-11)."""
import mimetypes
import re

from django.http import FileResponse, Http404
from apps.accounts.auth import SignedTokenAuthentication
from apps.accounts.permissions import IsActiveAppUser
from rest_framework.views import APIView

from apps.core.storage import open_media_stream

_SAFE_DIAGRAM_NAME_RE = re.compile(r"^[a-f0-9]{32}\.(png|jpg|webp)$")


class DiagramMediaView(APIView):
    """Serve validated Q&A diagram images safely without exposing MEDIA_ROOT/resources/."""

    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def get(self, request, filename: str):
        if not _SAFE_DIAGRAM_NAME_RE.match(filename):
            raise Http404("Image not found.")

        stream = open_media_stream("diagrams", filename)
        if stream is None:
            raise Http404("Image not found.")

        content_type, _ = mimetypes.guess_type(filename)
        resp = FileResponse(stream, content_type=content_type or "application/octet-stream")
        resp["X-Content-Type-Options"] = "nosniff"
        resp["Cache-Control"] = "private, max-age=86400"
        return resp
