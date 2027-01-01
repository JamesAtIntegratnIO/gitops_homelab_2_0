package main

import (
	"fmt"

	u "github.com/jamesatintegratnio/gitops_homelab_2_0/promises/_shared/kratixutil"
)

// Namespace and ServiceAccount of the platform-status-reconciler addon
// (addons/cluster-roles/control-plane/addons/platform-status-reconciler).
const (
	statusReconcilerNamespace      = "platform-status-reconciler"
	statusReconcilerServiceAccount = "platform-status-reconciler"
)

// buildStatusReaderRBAC lets the platform-status-reconciler read exactly one
// Secret, this vcluster's vc-<name> kubeconfig, which it checks for the
// KubeconfigAvailable condition. It replaces a cluster-wide get/list on every
// Secret in its ClusterRole (Trivy KSV-0041, 2027-01-01): that grant could
// read the 1Password tokens and the etcd client key along with the kubeconfig.
func buildStatusReaderRBAC(config *VClusterConfig) []u.Resource {
	name := fmt.Sprintf("%s-status-reader", config.Name)
	labels := u.MergeStringMap(map[string]string{
		"app.kubernetes.io/instance": config.Name,
		"app.kubernetes.io/name":     "status-reader",
	}, u.BaseLabels(config.WorkflowContext.PromiseName, config.Name))

	role := u.Resource{
		APIVersion: "rbac.authorization.k8s.io/v1",
		Kind:       "Role",
		Metadata:   u.ResourceMeta(name, config.TargetNamespace, labels, nil),
		Rules: []PolicyRule{
			{
				APIGroups:     []string{""},
				Resources:     []string{"secrets"},
				Verbs:         []string{"get"},
				ResourceNames: []string{fmt.Sprintf("vc-%s", config.Name)},
			},
		},
	}

	binding := u.Resource{
		APIVersion: "rbac.authorization.k8s.io/v1",
		Kind:       "RoleBinding",
		Metadata:   u.ResourceMeta(name, config.TargetNamespace, labels, nil),
		RoleRef: &u.RoleRef{
			APIGroup: "rbac.authorization.k8s.io",
			Kind:     "Role",
			Name:     name,
		},
		Subjects: []u.Subject{
			{
				Kind:      "ServiceAccount",
				Name:      statusReconcilerServiceAccount,
				Namespace: statusReconcilerNamespace,
			},
		},
	}

	return []u.Resource{role, binding}
}
