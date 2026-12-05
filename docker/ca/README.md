# Optional build-time CA bundle (local only)

Only for building the image behind a TLS-inspecting proxy, for example a sandboxed
build machine. Copy the proxy's CA bundle here as `extra-ca.pem`:

    cp /path/to/proxy-ca-bundle.pem docker/ca/extra-ca.pem
    docker compose build

`extra-ca.pem` is git-ignored and never committed. It is used only in the Dockerfile's
build stage while installing dependencies, and is not copied into the runtime image.
Ordinary builds (Cloud Build, `docker compose up` on a normal machine) leave this folder
as it is and need nothing here.
