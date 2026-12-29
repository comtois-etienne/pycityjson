import base64
import mimetypes
import os
from pathlib import Path

_URL_PREFIXES = ('http://', 'https://', 'data:image/')


def _encode_image(file_path: str | os.PathLike[str]) -> str:
    """
    Encode an image file as a base64 data URL.

    :param file_path: string or PathLike, path to the image file.
    :return: string, `data:<media type>;base64,<content>`.
    """
    media_type, _ = mimetypes.guess_type(Path(file_path).name, strict=False)
    if media_type is None or not media_type.startswith('image/'):
        raise ValueError(f'Not a supported image file: {file_path}')
    content = base64.b64encode(Path(file_path).read_bytes()).decode('ascii')
    return f'data:{media_type};base64,{content}'


def _image_to_attribute(image: str | os.PathLike[str]) -> str:
    """
    Convert an image reference to an attribute value.

    :param image: string or PathLike, URL kept as is, or path to a file to encode.
    :return: string, URL or base64 data URL.
    """
    if isinstance(image, str) and image.lower().startswith(_URL_PREFIXES):
        return image
    return _encode_image(image)
