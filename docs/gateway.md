# Local gateway and load balancing

Envoy Gateway implements Kubernetes Gateway API and provides HTTP routing and load balancing across reference service endpoints. The manifests in deploy/gateway expose only /api/v1 and /ui; metrics and control plane routes are not published.

Install a reviewed compatible Envoy Gateway release and Gateway API CRDs in a disposable local Kind cluster. Set the Envoy data plane service type to ClusterIP if the installed version supports it, or use local port-forwarding without allocating any cloud load balancer. Apply gateway.yaml and networkpolicy.yaml after the staging service exists. Verify Gateway and HTTPRoute Accepted and ResolvedRefs conditions and actual proxy namespace before testing. Port-forward the generated Envoy service to localhost; never bind this example to a public interface.

The HTTP listener is intended exclusively for local verification. A production listener requires TLS, authentication where appropriate, rate limits and explicit network policy. MetalLB and weighted Gateway API canary routing are not configured in this increment; existing Argo Rollouts use replica weights.

No AWS or other paid cloud resources are required or provisioned.
