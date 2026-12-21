"""POST and GET /v1/plots/{id}/photo, against moto's fake S3 (see fake_aws in conftest.py)."""
import boto3
import pytest
from botocore.client import BaseClient
from botocore.exceptions import ClientError, EndpointConnectionError, NoCredentialsError

import main
from tests.test_api import DEMO_FARM, NORTH_BLOCK, assert_problem

EAST_BLOCK = "d9a4e2c1-5e3f-4b6a-9c33-2e7f4a803003"
NORTH_KEY = f"{DEMO_FARM}/{NORTH_BLOCK}/photo"
JPEG = b"\xff\xd8\xff\xe0 a small jpeg"
BUCKET = "test-bucket"
REGION = "eu-north-1"


@pytest.fixture
def s3(monkeypatch):
    """The fake bucket, through its own client, so a test reads what the service really stored."""
    monkeypatch.setenv("AWS_S3_BUCKET", BUCKET)
    monkeypatch.setenv("AWS_REGION", REGION)
    client = boto3.client("s3", region_name=REGION)
    client.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION})
    return client


def stored(s3, key=NORTH_KEY):
    obj = s3.get_object(Bucket=BUCKET, Key=key)
    return obj["Body"].read(), obj["ContentType"]


def stored_keys(s3):
    return [obj["Key"] for obj in s3.list_objects_v2(Bucket=BUCKET).get("Contents", [])]


def break_s3(patch, error):
    """Every boto3 call raises error: what a fake bucket cannot do by itself."""
    def fail(self, operation_name, api_params):
        raise error
    patch.setattr(BaseClient, "_make_api_call", fail)


@pytest.fixture
def no_s3_calls(s3, monkeypatch):
    """Any call to S3 fails the test: AssertionError is not a boto3 error, so the service does not catch it."""
    break_s3(monkeypatch, AssertionError("S3 was called"))


def upload(client, plot_id=NORTH_BLOCK, data=JPEG, content_type="image/jpeg"):
    return client.post(f"/v1/plots/{plot_id}/photo", files={"file": ("north.jpg", data, content_type)})


S3_ERRORS = [
    pytest.param(NoCredentialsError(), id="no-credentials"),
    pytest.param(EndpointConnectionError(endpoint_url="https://s3.test"), id="s3-down"),
    pytest.param(ClientError({"Error": {"Code": "AccessDenied", "Message": "denied"}}, "PutObject"), id="access-denied"),
]


# --- Upload ---
@pytest.mark.parametrize("content_type", ["image/jpeg", "image/png", "image/webp"])
def test_upload_photo(client, s3, content_type):
    response = upload(client, content_type=content_type)
    assert response.status_code == 201
    assert response.json() == {"plot_id": NORTH_BLOCK, "key": NORTH_KEY, "content_type": content_type}
    assert stored_keys(s3) == [NORTH_KEY]
    assert stored(s3) == (JPEG, content_type)


def test_second_upload_overwrites(client, s3):
    upload(client, data=b"first", content_type="image/jpeg")
    response = upload(client, data=b"second", content_type="image/png")
    assert response.status_code == 201
    assert stored_keys(s3) == [NORTH_KEY]
    assert stored(s3) == (b"second", "image/png")
    photo = client.get(f"/v1/plots/{NORTH_BLOCK}/photo")
    assert photo.content == b"second"
    assert photo.headers["content-type"] == "image/png"


def test_upload_unknown_plot(client, no_s3_calls):
    assert_problem(upload(client, plot_id="no-such-plot"), 404, "NOT_FOUND")


@pytest.mark.parametrize("data, content_type", [
    pytest.param(b"", "image/jpeg", id="empty"),
    pytest.param(JPEG, "text/plain", id="not-an-image"),
    pytest.param(JPEG, "image/gif", id="gif"),
    pytest.param(b"x" * (5 * 1024 * 1024 + 1), "image/jpeg", id="over-5-mb"),
])
def test_upload_invalid_file(client, no_s3_calls, data, content_type):
    assert_problem(upload(client, data=data, content_type=content_type), 422, "VALIDATION")


def test_upload_exactly_5_mb(client, s3):
    assert upload(client, data=b"x" * (5 * 1024 * 1024)).status_code == 201


def test_upload_without_file_field(client, no_s3_calls):
    assert_problem(client.post(f"/v1/plots/{NORTH_BLOCK}/photo"), 422, "VALIDATION")


@pytest.mark.parametrize("error", S3_ERRORS)
def test_upload_s3_error_keeps_the_stored_photo(client, s3, monkeypatch, error):
    upload(client, data=b"first", content_type="image/jpeg")
    with monkeypatch.context() as patch:
        break_s3(patch, error)
        response = upload(client, data=b"second", content_type="image/png")
    assert_problem(response, 503, "UNAVAILABLE")
    assert response.headers["retry-after"]

    photo = client.get(f"/v1/plots/{NORTH_BLOCK}/photo")
    assert photo.content == b"first"
    assert photo.headers["content-type"] == "image/jpeg"


def test_upload_without_bucket_setting(client, no_s3_calls, monkeypatch):
    monkeypatch.delenv("AWS_S3_BUCKET")
    assert_problem(upload(client), 503, "UNAVAILABLE")


def test_upload_to_a_missing_bucket(client, s3, monkeypatch):
    monkeypatch.setenv("AWS_S3_BUCKET", "no-such-bucket")
    assert_problem(upload(client), 503, "UNAVAILABLE")
    assert_problem(client.get(f"/v1/plots/{NORTH_BLOCK}/photo"), 404, "NOT_FOUND")  # no key was saved


def test_upload_keeps_the_plot_json_unchanged(client, s3):
    before = client.get(f"/v1/plots/{NORTH_BLOCK}").json()
    upload(client)
    assert client.get(f"/v1/plots/{NORTH_BLOCK}").json() == before


# --- Download ---
def test_get_photo(client, s3):
    upload(client)
    response = client.get(f"/v1/plots/{NORTH_BLOCK}/photo")
    assert response.status_code == 200
    assert response.content == JPEG
    assert response.headers["content-type"] == "image/jpeg"


def test_get_photo_unknown_plot(client, s3):
    assert_problem(client.get("/v1/plots/no-such-plot/photo"), 404, "NOT_FOUND")


def test_get_photo_when_plot_has_none(client, s3, monkeypatch):
    upload(client)
    break_s3(monkeypatch, AssertionError("S3 was called"))
    assert_problem(client.get(f"/v1/plots/{EAST_BLOCK}/photo"), 404, "NOT_FOUND")


def test_get_photo_whose_object_is_gone_from_the_bucket(client, s3):
    upload(client)
    s3.delete_object(Bucket=BUCKET, Key=NORTH_KEY)
    assert_problem(client.get(f"/v1/plots/{NORTH_BLOCK}/photo"), 503, "UNAVAILABLE")


@pytest.mark.parametrize("error", S3_ERRORS)
def test_get_photo_s3_error(client, s3, monkeypatch, error):
    upload(client)
    break_s3(monkeypatch, error)
    response = client.get(f"/v1/plots/{NORTH_BLOCK}/photo")
    assert_problem(response, 503, "UNAVAILABLE")
    assert response.headers["retry-after"]


def test_get_photo_without_bucket_setting(client, s3, monkeypatch):
    upload(client)
    monkeypatch.delenv("AWS_S3_BUCKET")
    assert_problem(client.get(f"/v1/plots/{NORTH_BLOCK}/photo"), 503, "UNAVAILABLE")


# --- Delete plot ---
def test_delete_plot_with_photo(client, s3):
    upload(client)
    assert client.delete(f"/v1/plots/{NORTH_BLOCK}").status_code == 204
    assert_problem(client.get(f"/v1/plots/{NORTH_BLOCK}/photo"), 404, "NOT_FOUND")


# --- The real client ---
def test_s3_client_uses_the_region_setting(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "eu-north-1")
    assert main.s3_client().meta.region_name == "eu-north-1"


def test_no_test_can_reach_the_real_aws():
    # No s3 fixture here: the guard in conftest.py covers every test by itself.
    client = main.s3_client()
    assert client._request_signer._credentials.access_key == "FOOBARKEY"  # moto's own fake key
    # The real AWS would refuse the fake key (InvalidAccessKeyId). NoSuchBucket is moto's answer.
    with pytest.raises(ClientError) as error:
        client.put_object(Bucket="any-real-bucket", Key="k", Body=b"x")
    assert error.value.response["Error"]["Code"] == "NoSuchBucket"
