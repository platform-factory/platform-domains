"""Namespaced, non-serving Jobs for the disposable development probe."""

from pathlib import Path


IMAGE = (
    "docker.io/library/python:3.13-slim-bookworm@sha256:"
    "f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3"
)


def clients(data, other):
    docs = []
    for ns, services in ((data, ("writer", "reader")), (other, ("reader",))):
        docs.append(
            {
                "apiVersion": "v1",
                "kind": "Namespace",
                "metadata": {
                    "name": ns,
                    "labels": {"pod-security.kubernetes.io/enforce": "restricted"},
                },
            }
        )
        docs.append(
            {
                "apiVersion": "networking.k8s.io/v1",
                "kind": "NetworkPolicy",
                "metadata": {"name": "probe-only", "namespace": ns},
                "spec": {
                    "podSelector": {},
                    "policyTypes": ["Ingress", "Egress"],
                    "egress": [
                        {
                            "to": [
                                {
                                    "namespaceSelector": {
                                        "matchLabels": {
                                            "kubernetes.io/metadata.name": "kube-system"
                                        }
                                    },
                                    "podSelector": {
                                        "matchExpressions": [
                                            {
                                                "key": "k8s-app",
                                                "operator": "In",
                                                "values": ["kube-dns", "node-local-dns"],
                                            }
                                        ]
                                    },
                                }
                            ],
                            "ports": [{"protocol": p, "port": 53} for p in ("UDP", "TCP")],
                        },
                        {
                            "to": [{"ipBlock": {"cidr": "169.254.169.254/32"}}],
                            "ports": [{"protocol": "TCP", "port": p} for p in (80, 8080)],
                        },
                        {
                            "to": [
                                {
                                    "ipBlock": {
                                        "cidr": "0.0.0.0/0",
                                        "except": [
                                            "10.0.0.0/8",
                                            "172.16.0.0/12",
                                            "192.168.0.0/16",
                                            "169.254.0.0/16",
                                        ],
                                    }
                                }
                            ],
                            "ports": [{"protocol": "TCP", "port": 443}],
                        },
                    ],
                },
            }
        )
        for service in services:
            docs.append(
                {
                    "apiVersion": "v1",
                    "kind": "ServiceAccount",
                    "metadata": {"namespace": ns, "name": service},
                    "automountServiceAccountToken": False,
                }
            )
    return docs


def jobs(data, other, bucket, phase):
    source = Path(__file__).with_name("probe_client.py").read_text(encoding="utf-8")
    docs = []
    for role, ns, service in (
        ("writer", data, "writer"),
        ("reader", data, "reader"),
        ("foreign", other, "reader"),
    ):
        pod = {
            "serviceAccountName": service,
            "automountServiceAccountToken": False,
            "restartPolicy": "Never",
            "enableServiceLinks": False,
            "securityContext": {
                "runAsNonRoot": True,
                "runAsUser": 65532,
                "runAsGroup": 65532,
                "seccompProfile": {"type": "RuntimeDefault"},
            },
            "containers": [
                {
                    "name": "probe",
                    "image": IMAGE,
                    "command": ["python3", "-IBu", "-c", source, bucket, role, phase],
                    "securityContext": {
                        "readOnlyRootFilesystem": True,
                        "allowPrivilegeEscalation": False,
                        "capabilities": {"drop": ["ALL"]},
                    },
                    "resources": {
                        "requests": {"cpu": "10m", "memory": "32Mi"},
                        "limits": {"cpu": "100m", "memory": "64Mi"},
                    },
                }
            ],
        }
        docs.append(
            {
                "apiVersion": "batch/v1",
                "kind": "Job",
                "metadata": {"name": f"{role}-{phase}", "namespace": ns},
                "spec": {
                    "backoffLimit": 0,
                    "activeDeadlineSeconds": 720,
                    "template": {"spec": pod},
                },
            }
        )
    return docs
