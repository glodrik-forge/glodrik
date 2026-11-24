#!/bin/sh
# GIT_ASKPASS for Glodrik's project sync (projects.py): git asks "Username for ..." and
# "Password for ..."; the answers are in the job's tmpfs directory, never in the clone's configuration.
case "$1" in
  Username*) f=username ;;
  *) f=password ;;
esac
[ -f "/runner/secrets/$f" ] && cat "/runner/secrets/$f"
