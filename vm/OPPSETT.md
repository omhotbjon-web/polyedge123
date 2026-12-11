# Polymarket-testene på Oracle Cloud (gratis)

Du trenger én fil: **polyedge_vm.tar.gz**. Last den ned fra chatten først.
Alt foregår i nettleseren, og du trenger ingenting installert på PC-en.

## 1. Lag konto (ca. 10 min)
1. Gå til **oracle.com/cloud/free** og trykk «Start for free».
2. Du må legge inn et kort for å bekrefte kontoen. «Always Free»-ressursene koster ingenting, og du blir ikke belastet så lenge du ikke oppgraderer kontoen selv.
3. **Home region:** velg **Sweden Central (Stockholm)**. Er den ikke tilgjengelig, velg en annen i Europa. Du kan ikke bytte region senere.

## 2. Lag en SSH-nøkkel i Cloud Shell
1. Når du er logget inn, trykker du på **>_**-ikonet øverst til høyre («Cloud Shell»). Det åpnes et terminalvindu nederst.
2. Lim inn denne kommandoen og trykk Enter:
   ```
   ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519 && cat ~/.ssh/id_ed25519.pub
   ```
3. Kopier hele linjen som starter med `ssh-ed25519 ...`.

## 3. Lag maskinen
Gå til menyen (☰) → **Compute → Instances → Create instance**, og velg dette:
- **Image:** trykk «Change image», velg **Ubuntu** og deretter **Canonical Ubuntu 24.04**.
- **Shape:** trykk «Change shape», velg **Ampere** og deretter **VM.Standard.A1.Flex**. Sett **2 OCPU** og **12 GB minne**. Det er innenfor gratisgrensen.
- **Networking:** la den lage nytt VCN og «public subnet». Sjekk at «Assign a public IPv4 address» er på.
- **SSH keys:** velg «Paste public keys» og lim inn linjen fra steg 2.
- Trykk **Create**. Vent til status er «Running», og kopier **Public IP address**.

Får du feilmeldingen «Out of capacity»? Prøv en annen «Availability domain», 1 OCPU og 6 GB, eller prøv igjen litt senere.

## 4. Åpne port 8080 (for dashbordet)
På instans-siden trykker du på **Subnet**-lenken, deretter **Security Lists** og så **Default Security List**. Trykk **Add Ingress Rules**:
- Source CIDR: `0.0.0.0/0`
- Destination port range: `8080`
- Trykk **Add**.

## 5. Last opp og start (ca. 5 min)
1. I Cloud Shell trykker du på tannhjulet/menyen øverst i terminalvinduet, velger **Upload** og laster opp **polyedge_vm.tar.gz**.
2. Lim inn denne kommandoen. Bytt ut `IP` med Public IP fra steg 3, begge steder:
   ```
   scp -o StrictHostKeyChecking=no polyedge_vm.tar.gz ubuntu@IP: && ssh -t ubuntu@IP 'tar xzf polyedge_vm.tar.gz && bash vm_setup.sh omhotbjon-web/polyedge123'
   ```
3. Etter et par minutter skriver den ut en **nøkkel** (en linje som starter med `ssh-ed25519`) og en lenke til GitHub. Gjør slik:
   - Åpne lenken. Ved «Title» skriver du `oracle-vm`, og ved «Key» limer du inn linjen.
   - Kryss av **Allow write access** og trykk **Add key**.
   - Gå tilbake til Cloud Shell og trykk Enter.

   Dette er bare en offentlig nøkkel, og den gir tilgang til dette ene repoet. Den er ikke hemmelig.
4. Til slutt står det «FERDIG» og en adresse som starter med `http://IP:8080/...`. Ta vare på den. Det er dashbordet ditt, og det oppdateres hvert 10. minutt.

## Etterpå
- Testene kjører døgnet rundt uten Claude, og de starter av seg selv igjen hvis maskinen restartes.
- **status.txt** (samme adresse + `status.txt`) viser om alt kjører. Send meg et skjermbilde hvis noe ser rart ut.
- Maskinen sender logger og resultater til GitHub-repoet hvert 30. minutt og henter ny kode derfra hvert 5. minutt. Claude kan derfor lese dataene og endre testene uten at du gjør noe.
- Adressen inneholder en tilfeldig kode, så bare de som har lenken kan se dashbordet.
