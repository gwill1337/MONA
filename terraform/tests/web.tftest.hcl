# Terraform >= 1.7. Run with: terraform test -var-file=terraform.tfvars.example
mock_provider "kind" {}
mock_provider "helm" {}
mock_provider "random" {}
mock_provider "null" {}

run "loopback_by_default" {
  command = plan
  assert {
    condition = (
      length(kind_cluster.mona_cluster.kind_config[0].node[0].extra_mounts) == 0 &&
      alltrue([for p in kind_cluster.mona_cluster.kind_config[0].node[0].extra_port_mappings :
        p.listen_address == "127.0.0.1" && p.container_port != 30443
      ])
    )
    error_message = "Local mode must not publish HTTPS or mount PKI data."
  }
}

run "internal_web" {
  command = plan
  variables {
    app_mode   = "internal"
    app_bind   = "192.168.1.10"
    app_port   = 31081
    https_port = 9443
    app_host   = "mona.home.arpa"
  }
  assert {
    condition = (
      length(kind_cluster.mona_cluster.kind_config[0].node[0].extra_port_mappings) == 7 &&
      alltrue([for p in kind_cluster.mona_cluster.kind_config[0].node[0].extra_port_mappings :
        p.container_port == 30443 ? p.host_port == 9443 && p.listen_address == var.app_bind :
        p.container_port == 30081 ? p.host_port == 31081 && p.listen_address == var.app_bind :
        p.host_port == p.container_port && p.listen_address == "127.0.0.1"
      ])
    )
    error_message = "Only the HTTP and HTTPS ports should be bound to the selected interface."
  }
  assert {
    condition = (
      one(kind_cluster.mona_cluster.kind_config[0].node[0].extra_mounts).container_path == "/var/local/mona-caddy" &&
      one(kind_cluster.mona_cluster.kind_config[0].node[0].extra_mounts).host_path == abspath(pathexpand("~/.mona/kind/caddy"))
    )
    error_message = "Keep the Caddy CA outside the node."
  }
  assert {
    condition = (
      yamldecode(helm_release.mona_app.values[1]).web.httpsPort == 9443 &&
      yamldecode(helm_release.mona_app.values[1]).web.host == var.app_host &&
      yamldecode(helm_release.mona_app.values[1]).web.mode == "internal"
    )
    error_message = "The Helm release must use the external address and port."
  }
}

run "reject_insecure_cookie" {
  command = plan
  variables {
    app_mode       = "internal"
    app_bind       = "192.168.1.10"
    secure_cookies = false
  }
  expect_failures = [kind_cluster.mona_cluster]
}

run "reject_port_collision" {
  command = plan
  variables {
    app_mode   = "internal"
    app_bind   = "192.168.1.10"
    https_port = 30081
  }
  expect_failures = [kind_cluster.mona_cluster]
}

run "reject_url_as_cert_name" {
  command = plan
  variables {
    app_host = "https://mona.home.arpa/"
  }
  expect_failures = [var.app_host]
}
