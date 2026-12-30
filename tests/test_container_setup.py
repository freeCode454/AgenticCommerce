"""Container setup is opt-in and never rewrites object storage policies."""
import json
from unittest.mock import Mock

import pytest
from minio.error import S3Error

from docker.prepare import check_target, prepare_storage


def test_initialize_only_empty_and_upgrade_only_baselined() -> None:
    existing = {"ac_tenant", "ac_user", "alembic_version"}
    check_target(set(), initialize=True)
    check_target(existing, initialize=False)
    with pytest.raises(RuntimeError):
        check_target(existing, initialize=True)
    for tables in (set(), {"ac_user"}, {"alembic_version", "ac_tenant"}):
        with pytest.raises(RuntimeError):
            check_target(tables, initialize=False)


@pytest.mark.parametrize("principal", ["*", {"AWS": "*"}, {"AWS": ["*"]}])
def test_reject_public_storage_without_mutating_existing_policy(principal: object) -> None:
    client = Mock()
    client.bucket_exists.return_value = True
    client.get_bucket_policy.return_value = json.dumps({
        "Statement": [{"Effect": "Allow", "Principal": principal, "Action": "s3:GetObject"}],
    })
    with pytest.raises(RuntimeError):
        prepare_storage(client)
    client.make_bucket.assert_not_called()
    client.set_bucket_policy.assert_not_called()
    client.delete_bucket_policy.assert_not_called()


def test_private_bucket_without_policy_and_storage_access_errors() -> None:
    client = Mock()
    client.bucket_exists.return_value = False
    client.get_bucket_policy.side_effect = S3Error(Mock(), "NoSuchBucketPolicy", "", "", "", "")
    prepare_storage(client)
    client.make_bucket.assert_called_once()
    client.get_bucket_policy.side_effect = S3Error(Mock(), "AccessDenied", "", "", "", "")
    with pytest.raises(S3Error):
        prepare_storage(client)
