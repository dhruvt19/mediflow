FROM node:22-bookworm-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb AS build
WORKDIR /src
ENV NEXT_TELEMETRY_DISABLED=1
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts
COPY . .
RUN mkdir -p public
RUN npm run build

FROM gcr.io/distroless/cc-debian13:nonroot@sha256:29ee70762214fe8190cea04ef1c0a84a8365879e047ce8f911ae5a5ab2355fa2 AS runtime-base

FROM python:3.12-slim@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b AS runtime-patches
WORKDIR /runtime-patch
COPY runtime_os_patch.py runtime-os-lock.json ./
COPY --from=runtime-base /var/lib/dpkg/status.d/libc6.md5sums ./original.md5sums
RUN apt-get update && python runtime_os_patch.py

FROM runtime-base
COPY --from=runtime-patches /runtime-patch/root/ /
COPY --from=runtime-patches /runtime-patch/status.d/ /var/lib/dpkg/status.d/
COPY --from=runtime-patches /runtime-patch/provenance.json /app/provenance/runtime-os.json
# Keep the exact build-stage Node binary; the server needs no package manager or shell.
COPY --from=build /usr/local/bin/node /usr/local/bin/node
COPY --from=build /usr/local/LICENSE /usr/local/share/licenses/node/LICENSE
WORKDIR /app
ENV NODE_ENV=production
ENV HOSTNAME=0.0.0.0 PORT=3000 NEXT_TELEMETRY_DISABLED=1
COPY --from=build --chown=65532:65532 /src/.next/standalone /app
COPY --from=build --chown=65532:65532 /src/.next/static /app/.next/static
COPY --from=build --chown=65532:65532 /src/public /app/public
USER 65532:65532
EXPOSE 3000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
    CMD ["/usr/local/bin/node", "-e", "fetch('http://127.0.0.1:3000/login').then(r=>{if(!r.ok)process.exit(1)}).catch(()=>process.exit(1))"]
CMD ["/usr/local/bin/node", "server.js"]
