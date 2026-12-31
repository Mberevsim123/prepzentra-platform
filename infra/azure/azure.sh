#!/usr/bin/env bash
# The PrepZentra test server on Azure. Run in Azure Cloud Shell (Bash), from the repository folder:
#   ./infra/azure/azure.sh create | deploy | admin <email> | logs | shell | stop | start | delete
# SITE_NAME (required the first time) becomes the address: https://SITE_NAME.REGION.cloudapp.azure.com
set -euo pipefail
cd "$(dirname "$0")/../.."
GROUP=prepzentra-test VM=prepzentra-test LOGIN=prepzentra
REGION="${REGION:-southafricanorth}"

host() { az network public-ip list -g "$GROUP" --query "[0].dnsSettings.fqdn" -o tsv; }
allow_me() {  # SSH is closed to everyone except the address you are using now
  local me; me=$(curl -fsS https://api.ipify.org)
  az network nsg rule create -g "$GROUP" --nsg-name "${VM}NSG" -n ssh-owner --priority 100 --access Allow --protocol Tcp \
    --destination-port-ranges 22 --source-address-prefixes "$me/32" -o none
}
on_server() { ssh -o StrictHostKeyChecking=accept-new "$@"; }

case "${1:-}" in
  create)
    : "${SITE_NAME:?for example: SITE_NAME=prepzentra-test ./infra/azure/azure.sh create}"
    az group create -n "$GROUP" -l "$REGION" -o none
    created=
    for size in Standard_B2as_v2 Standard_B2s_v2 Standard_B2ms; do  # 2 vCPU, 8 GB; free accounts may be refused some sizes
      echo "Creating the server ($size)"
      if az vm create -g "$GROUP" -n "$VM" -l "$REGION" --image Ubuntu2404 --size "$size" --admin-username "$LOGIN" \
        --generate-ssh-keys --os-disk-size-gb 64 --storage-sku StandardSSD_LRS --public-ip-sku Standard \
        --public-ip-address-dns-name "$SITE_NAME" --nsg-rule NONE -o none; then created=1; break; fi
    done
    [ -n "$created" ] || { echo "Azure refused every size in $REGION. Read its message above; try REGION=westeurope."; exit 1; }
    az network nsg rule create -g "$GROUP" --nsg-name "${VM}NSG" -n website --priority 200 --access Allow --protocol Tcp \
      --destination-port-ranges 80 443 -o none
    echo "Ready. Next: ./infra/azure/azure.sh deploy   (address: https://$(host))"
    ;;
  deploy)
    allow_me; H=$(host)
    git archive HEAD | on_server "$LOGIN@$H" 'sudo rm -rf /opt/prepzentra.new && sudo mkdir -p /opt/prepzentra.new && sudo tar x -C /opt/prepzentra.new && sudo rm -rf /opt/prepzentra && sudo mv /opt/prepzentra.new /opt/prepzentra'
    on_server -t "$LOGIN@$H" "sudo SITE_HOST=$H bash /opt/prepzentra/infra/azure/server-setup.sh"
    ;;
  admin)
    allow_me; H=$(host)
    on_server -t "$LOGIN@$H" "cd /opt/prepzentra/infra/azure && sudo SITE_HOST=$H docker compose exec api python -m app.cli create-user $(printf %q "${2:?email address}") super_admin"
    ;;
  logs)
    allow_me; H=$(host)
    on_server -t "$LOGIN@$H" "cd /opt/prepzentra/infra/azure && sudo SITE_HOST=$H docker compose logs --tail 200 -f api worker web proxy"
    ;;
  shell) allow_me; on_server -t "$LOGIN@$(host)" ;;
  stop) az vm deallocate -g "$GROUP" -n "$VM" && echo "Stopped. The disk and address still cost a little." ;;
  start) az vm start -g "$GROUP" -n "$VM" ;;
  delete) az group delete -n "$GROUP" ;;  # asks for confirmation; removes the server and all its data
  *) sed -n 2,5p "$0"; exit 2 ;;
esac
