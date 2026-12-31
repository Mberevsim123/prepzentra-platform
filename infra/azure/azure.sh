#!/usr/bin/env bash
# The PrepZentra server on Azure. Run in Azure Cloud Shell (Bash), from the repository folder:
#   ./infra/azure/azure.sh create | deploy | admin <email> | set <NAME> | settings | logs | shell | stop | start | delete
# SITE_NAME (required the first time) becomes the address: https://SITE_NAME.REGION.cloudapp.azure.com
set -euo pipefail
cd "$(dirname "$0")/../.."
GROUP=prepzentra VM=prepzentra LOGIN=prepzentra
REGION="${REGION:-southafricanorth}"

host() { az network public-ip list -g "$GROUP" --query "[0].dnsSettings.fqdn" -o tsv; }
allow_me() {  # SSH is closed to everyone except the address you are using now
  local me; me=$(curl -fsS https://api.ipify.org)
  az network nsg rule create -g "$GROUP" --nsg-name "${VM}NSG" -n ssh-owner --priority 100 --access Allow --protocol Tcp \
    --destination-port-ranges 22 --source-address-prefixes "$me/32" -o none
  if [ ! -f ~/.ssh/id_rsa ]; then  # Cloud Shell forgets its files without storage: give the server a new key
    echo "Making a new server key"
    mkdir -p -m 700 ~/.ssh
    ssh-keygen -q -t rsa -b 4096 -N '' -f ~/.ssh/id_rsa
    az vm user update -g "$GROUP" -n "$VM" -u "$LOGIN" --ssh-key-value "$(cat ~/.ssh/id_rsa.pub)" -o none
  fi
}
on_server() { ssh -o StrictHostKeyChecking=accept-new "$@"; }

case "${1:-}" in
  create)
    : "${SITE_NAME:?for example: SITE_NAME=prepzentra ./infra/azure/azure.sh create}"
    az group create -n "$GROUP" -l "$REGION" -o none
    created=
    for size in Standard_B2as_v2 Standard_B2s_v2 Standard_B2ms; do  # 2 vCPU, 8 GB; free accounts may be refused some sizes
      echo "Creating the server ($size)"
      if az vm create -g "$GROUP" -n "$VM" -l "$REGION" --image Ubuntu2404 --size "$size" --admin-username "$LOGIN" \
        --generate-ssh-keys --os-disk-size-gb 64 --storage-sku StandardSSD_LRS --public-ip-sku Standard \
        --public-ip-address-dns-name "$SITE_NAME" --nsg-rule NONE -o none; then created=1; break; fi
    done
    [ -n "$created" ] || { echo "Azure refused every size in $REGION. Read its message above. To try another region: ./infra/azure/azure.sh delete, then add REGION=northeurope (or uksouth, francecentral) in front of create."; exit 1; }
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
    [[ "${2:-}" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]] || { echo "Add the email address, for example: azure.sh admin name@example.com"; exit 1; }
    allow_me; H=$(host)
    on_server -t "$LOGIN@$H" "cd /opt/prepzentra/infra/azure && sudo SITE_HOST=$H docker compose exec api python -m app.cli create-user $(printf %q "$2") super_admin"
    ;;
  set)  # for example: azure.sh set GEMINI_API_KEY
    N="${2:?setting name, for example GEMINI_API_KEY}"
    read -rsp "Paste the value for $N, then press Enter. It stays hidden: " V; echo
    allow_me; H=$(host); D=/opt/prepzentra/infra/azure
    on_server "$LOGIN@$H" "sudo tee $D/server-set.sh >/dev/null" < infra/azure/server-set.sh
    printf '%s' "$V" | on_server "$LOGIN@$H" "sudo SITE_HOST=$H bash $D/server-set.sh $(printf %q "$N")"
    ;;
  settings)  # names only; the values stay on the server
    allow_me
    on_server "$LOGIN@$(host)" "sudo sed -nE \"s/^([A-Z0-9_]+)=('')?\\\$/\\1  EMPTY/p; s/^([A-Z0-9_]+)=.+/\\1  filled in/p\" /etc/prepzentra/app.env | sort -u"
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
