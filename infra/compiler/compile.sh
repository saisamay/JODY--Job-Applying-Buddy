#!/bin/sh
set -eu
umask 077
cat >resume.tex
timeout -k 1 8 pdflatex -no-shell-escape -halt-on-error -interaction=batchmode resume.tex >/dev/null 2>&1
test -s resume.pdf
if grep -Eq 'Overfull .*[hv]box|Missing character:' resume.log; then exit 1; fi
test "$(wc -c <resume.pdf)" -le 2097152
cat resume.pdf
