"""Lightweight performance smoke tests (plan §20.7). Real targets are agreed from launch traffic estimates and
measured with the load scripts in `scripts/loadtest_practice.py` against staging; these guard against regressions."""

from __future__ import annotations

import statistics
import time

import pytest

from tests.finance import catalogue, pay
from tests.helpers import API, make_customer

pytestmark = pytest.mark.performance


def _p95(samples: list[float]) -> float:
    return statistics.quantiles(samples, n=20)[18]


def test_catalogue_and_search_latency(client):
    catalogue(client, 3)
    samples_list, samples_search = [], []
    for _ in range(40):
        t = time.perf_counter()
        assert client.get(API + "/products", params={"page_size": 20}).status_code == 200
        samples_list.append(time.perf_counter() - t)
        t = time.perf_counter()
        assert client.get(API + "/search", params={"q": "mathematics"}).status_code == 200
        samples_search.append(time.perf_counter() - t)
    assert _p95(samples_list) < 0.25, _p95(samples_list)
    assert _p95(samples_search) < 0.25, _p95(samples_search)


def test_purchase_throughput(client):
    products = catalogue(client, 1)
    start = time.perf_counter()
    for _ in range(5):
        pay(client, make_customer(client), products)
    per_purchase = (time.perf_counter() - start) / 5
    assert per_purchase < 3.0, per_purchase  # end-to-end incl. watermarking + receipt PDF in-process
