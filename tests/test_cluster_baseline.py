import numpy as np

from app.pipelines.cluster_pipeline import ClusterPipeline


def test_clusters_use_all_dimensions():
    # Both clusters have identical first-coordinate values. A sort into bins
    # cannot distinguish them; full-vector clustering must separate y instead.
    values = np.array([[0, -10], [0, 10], [0, -9.9], [0, 10.1]], dtype=np.float32)
    labels = ClusterPipeline._cluster_vectors(values, 2)
    assert labels[0] == labels[2]
    assert labels[1] == labels[3]
    assert labels[0] != labels[1]
