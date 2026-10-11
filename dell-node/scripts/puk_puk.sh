#!/bin/bash
# Puk puk — meldowanie się do FROG że żyjemy
# Używamy klucza Dell (id_rsa_jellyfin) bo ten sam klucz jest wrzucony na FROG
ssh -p [FROG_SSH_PORT] -o StrictHostKeyChecking=no -o BatchMode=yes -i ~/.ssh/id_rsa_jellyfin frog@[FROG_HOST] 'date > ~/watchdog/last_puk.txt' 2>/dev/null
