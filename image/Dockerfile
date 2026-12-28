# macbox's two images. `phone` runs one iPhone; `dev` holds what Apple's toolchain needs to build and to run Metro.
# x86Sim, Apple's runtime and the SDK are mounted, never part of an image.

# 26.10 for Mesa 26.2, the Vulkan driver the phones draw with
FROM ubuntu:26.10 AS phone
ENV DEBIAN_FRONTEND=noninteractive
# libssl3t64: Darling links OpenSSL 3, and 26.10's default is 4. ffmpeg: recordings.
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl openssl iproute2 procps python3 libssl3t64 libx11-6 libxext6 libxrandr2 \
    mesa-vulkan-drivers libvulkan1 ffmpeg \
 && rm -rf /var/lib/apt/lists/*
ARG X86SIM_VERSION
ENV HOME=/work TMPDIR=/work/tmp XDG_RUNTIME_DIR=/run/user/1000 X86SIM_ROOT=/work/data X86SIM_DATA=/work/data \
    X86SIM_CACHE=/work/cache X86SIM_SCRATCH=/work/cache X86SIM_VERSION=$X86SIM_VERSION \
    X86SIM_APP=/work/data/app/$X86SIM_VERSION X86SIM_DARLING_STAGE=/work/data/app/$X86SIM_VERSION/darling \
    X86SIM_DARLING_MODE=nonroot A64_PREFIX_HEAL=0 X86SIM_NO_AUTO_AOT=1 X86SIM_AOT_AUTOUPDATE=0 X86SIM_MAX_LOAD=0 \
    X86SIM_AUDIO=0 PYTHONDONTWRITEBYTECODE=1
COPY x86sim /usr/local/bin/x86sim
RUN mkdir -p /work/data/var /work/data/app /work/data/runtimes /work/cache && cd /work/data \
 && for d in cli host linux tests tools; do ln -s "app/$X86SIM_VERSION/$d" "$d"; done \
 && ln -s "app/$X86SIM_VERSION/darling-nonroot" darling-prefix && chown -R 1000:1000 /work
WORKDIR /work

# 26.04: the newest Ubuntu swift.org builds for
FROM ubuntu:26.04 AS dev
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl git openssh-client openssl unzip zip xz-utils rsync jq file procps patch make pkg-config ninja-build \
    bsdextrautils bc uuid-runtime tzdata python3 python3-pil python3-venv binutils g++ libc6-dev \
    libcurl4-openssl-dev libedit2 libsqlite3-dev libxml2-dev libncurses-dev libz3-4 zlib1g-dev libzstd-dev liblzma-dev \
    libssl-dev libimobiledevice-dev librsvg2-bin poppler-utils libheif-examples nodejs npm \
 && rm -rf /var/lib/apt/lists/*
ARG X86SIM_VERSION
ENV HOME=/root X86SIM_ROOT=/root/x86sim X86SIM_DATA=/root/x86sim X86SIM_VERSION=$X86SIM_VERSION \
    X86SIM_CACHE=/root/.cache/x86sim X86SIM_SCRATCH=/root/.cache/x86sim X86SIM_APP=/x86sim/$X86SIM_VERSION \
    X86SIM_DARLING_STAGE=/x86sim/$X86SIM_VERSION/darling X86SIM_DARLING_MODE=nonroot A64_PREFIX_HEAL=0 \
    X86SIM_NO_AUTO_AOT=1 COCOAPODS_ALLOW_ROOT=1 XCODEBUILD_PACKAGE_ENGINE=swiftpm EXPO_NO_TELEMETRY=1 CI=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends ccache && rm -rf /var/lib/apt/lists/*
# Compiled C, C++ and Objective-C, found again by content: every `expo prebuild` writes all native files with new dates.
# Swift is not cached. No CCACHE_BASEDIR: relative paths break Clang's modules ("was built in directory ...").
ENV CCACHE_DIR=/root/.cache/ccache CCACHE_MAXSIZE=8G CCACHE_DEPEND=1 CCACHE_FILECLONE=1 \
    CCACHE_COMPILERCHECK=mtime CCACHE_SLOPPINESS=modules,include_file_mtime,include_file_ctime,pch_defines,time_macros,system_headers,ivfsoverlay
# Projects' script phases say /bin/sh and mean macOS's, which is bash. /private: a Mac's name for these folders
RUN ln -sf bash /usr/bin/sh && ln -sf bash /usr/bin/dash && mkdir /private && ln -s /tmp /var /etc /private/
COPY x86sim rsync /usr/local/bin/
