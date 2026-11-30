FROM python:3.12-slim AS base

ENV PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/visionguard/bin:$PATH"

FROM base AS build

ARG TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu

RUN python -m venv /opt/visionguard
WORKDIR /build
COPY requirements-container.txt ./
RUN python -m pip install --index-url "$TORCH_INDEX_URL" "torch>=2.2.1,<3" "torchvision>=0.17.1,<1" \
    && python -m pip install -r requirements-container.txt \
    && python -m pip install --no-deps "boxmot==19.0.0"

COPY pyproject.toml ./
COPY src ./src
RUN python -m pip install --no-deps .

FROM base AS runtime

# The headless OpenCV and imageio-ffmpeg wheels supply the image and video runtime.
RUN groupadd --system visionguard \
    && useradd --system --gid visionguard --create-home visionguard \
    && install -d -o visionguard -g visionguard /var/lib/visionguard
COPY --from=build /opt/visionguard /opt/visionguard
WORKDIR /var/lib/visionguard
USER visionguard
ENTRYPOINT ["visionguard-ai"]
