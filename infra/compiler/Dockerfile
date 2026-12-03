FROM debian:bookworm-slim@sha256:e67eeead736ff7bbe258ef088bff683635c561b1fcfefad0806c1df4ab49ce0e
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends texlive-latex-base=2022.20230122-3 && rm -rf /var/lib/apt/lists/*
ENV HOME=/work TEXMFOUTPUT=/work openin_any=p openout_any=p SOURCE_DATE_EPOCH=946684800 FORCE_SOURCE_DATE=1
USER 65534:65534
WORKDIR /work
COPY compile.sh /usr/local/bin/jody-compile
ENTRYPOINT ["/usr/bin/setpriv","--no-new-privs","/bin/sh","/usr/local/bin/jody-compile"]
