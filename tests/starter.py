"""What a filled starter holds in k8s/, checked without Helm."""

from registry import model

ENVIRONMENTS = ("dev", "staging", "prod")
CHART = {
    "apiVersion": "v2",
    "version": "0.0.0",
    "dependencies": [
        {
            "name": "workload",
            "version": "1.3.0",
            "repository": "https://github.com/platform-factory/platform-blueprints"
            "/releases/download/workload-1.3.0",
        }
    ],
}
PROFILE = {
    "http": {"replicas": 1},
    "worker": {"replicas": 1},
    "job": {"backoffLimit": 1, "activeDeadlineSeconds": 300},
    "cronjob": {"schedule": "0 2 * * *", "backoffLimit": 1, "activeDeadlineSeconds": 300},
}


def check(test, files, name, profile):
    """files maps each repository path to its contents."""
    expected = {
        f"k8s/{env}/{name}/{leaf}" for env in ENVIRONMENTS for leaf in ("Chart.yaml", "values.yaml")
    }
    test.assertEqual({path for path in files if path.startswith("k8s/")}, expected)
    for env in ENVIRONMENTS:
        test.assertEqual(model.parse(files[f"k8s/{env}/{name}/Chart.yaml"]), CHART | {"name": name})
        test.assertEqual(
            model.parse(files[f"k8s/{env}/{name}/values.yaml"]),
            {
                "workload": {
                    "name": name,
                    "type": profile,
                    "image": {"repository": f"registry.invalid/{name}", "tag": "unpublished"},
                    **PROFILE[profile],
                    "resources": {
                        "requests": {"cpu": "50m", "memory": "96Mi"},
                        "limits": {"cpu": "250m", "memory": "256Mi"},
                    },
                }
            },
        )


def read_tree(repo):
    return {
        path.relative_to(repo).as_posix(): path.read_text()
        for path in (repo / "k8s").rglob("*")
        if path.is_file()
    }
