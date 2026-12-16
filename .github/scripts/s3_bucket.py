# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Creates the bucket GLODRIK_LIBRARY_S3_* name, once the S3 server answers (api.sh)."""

import os
import time

import boto3

s3 = boto3.client(
    "s3",
    endpoint_url=os.environ["GLODRIK_LIBRARY_S3_ENDPOINT"],
    region_name=os.environ["GLODRIK_LIBRARY_S3_REGION"],
    aws_access_key_id=os.environ["GLODRIK_LIBRARY_S3_ACCESS_KEY"],
    aws_secret_access_key=os.environ["GLODRIK_LIBRARY_S3_SECRET_KEY"],
)
for attempt in range(30):
    try:
        s3.create_bucket(Bucket=os.environ["GLODRIK_LIBRARY_S3_BUCKET"])
        break
    except s3.exceptions.BucketAlreadyOwnedByYou:
        break
    except Exception:
        if attempt == 29:
            raise
        time.sleep(2)
