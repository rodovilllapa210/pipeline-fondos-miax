# Despliegue EC2 independiente

El dashboard está desplegado y se validaron el acceso público con datos reales,
los filtros y el arranque automático tras reiniciar EC2; véase
[Validación](../docs/validacion.md). Esta raíz no modifica `terraform/`, el rol OIDC,
GitHub Actions ni el Scheduler. Crear o actualizar recursos requiere revisión y una
identidad administrativa autorizada, sin guardar credenciales en Terraform o archivos.
Los comandos siguientes son procedimientos operativos; no se ejecutan en este cierre.

## Información que debe aportar el operador

- Bucket de estado existente, con acceso administrativo y bloqueo S3. La clave nueva
  está fijada a `fund-intelligence/terraform.tfstate`; no usar la clave del pipeline.
- `vpc_id` y `subnet_id` reales en `eu-west-3`. Comprobar que la subred tenga salida a
  Internet mediante Internet Gateway y permita una IPv4 pública. Terraform comprueba
  que pertenece a la VPC; no presupone una VPC por defecto ni crea redes nuevas.
- `ssh_key_name`: nombre de un key pair EC2 ya existente y su clave privada custodiada
  fuera del repositorio. La clave privada no se incorpora a Terraform.
- `ssh_cidr`: IPv4 pública de administración con /32. Se rechazan rangos más amplios.

`terraform.tfvars.example` contiene marcadores y una IP documental; sustituirlos todos.
`region`, `instance_type`, `bucket`, `database`, `table` y `workgroup` tienen valores
por defecto documentados en `variables.tf`. Mantener el contrato Athena validado.

## Recursos y permisos

EC2 Amazon Linux 2023 x86_64, AMI seleccionada en el momento del despliegue mediante el
parámetro público SSM de AWS. Instancia `t3.small` (2 GiB), disco gp3 cifrado de 12 GiB
que se elimina con la instancia y créditos CPU en modo standard. IMDSv2 obligatorio.
Un cambio posterior de la AMI puede reemplazar la instancia: revisar el plan y volver
a instalar el paquete cuando corresponda.

Security group: 8501 público para HTTP de la demostración, SSH solo desde la IPv4
indicada y salida HTTPS para AWS/paquetes. El instance profile permite consultas y
resultados únicamente en `pipeline-fondos`, lectura de metadatos de esta tabla y lectura
de `curated/fondos/`. Solo puede escribir en `athena-results/`; no puede modificar Glue,
escribir Parquet, leer documentos originales ni invocar Bedrock o Lambda.
La IAM completa está en `terraform_streamlit/iam.tf`; no se concede acceso administrativo
a la instancia. La configuración de ubicación de resultados se fuerza en el workgroup
existente del pipeline, que debe seguir privado y con su límite de 100 MiB.

HTTP público es temporal y sirve exclusivamente para la presentación académica sin
secretos ni documentos sensibles. Para producción se requiere HTTPS y revisar acceso,
operación y costes. No incluir cookies de autenticación ni información privada en esta demo.

## Reproducir el despliegue, solo tras aprobación

Desde la raíz del repositorio, después de revisar los cambios y hacer el commit:

```powershell
Copy-Item terraform_streamlit/terraform.tfvars.example terraform_streamlit/terraform.tfvars
# Editar terraform.tfvars con VPC, subred, key pair e IPv4 de administración verificados.
terraform -chdir=terraform_streamlit init '-backend-config=bucket=BUCKET_ESTADO_EXISTENTE'
terraform -chdir=terraform_streamlit plan -out=dashboard.tfplan
terraform -chdir=terraform_streamlit apply dashboard.tfplan
$ipDashboard = terraform -chdir=terraform_streamlit output -raw public_ip
terraform -chdir=terraform_streamlit output -raw public_url
```

La identidad administrativa necesita permisos para estos recursos EC2/red/IAM, lectura
del parámetro SSM público y acceso al backend independiente. No añadirlos al rol OIDC.
No ejecutar plan/apply durante la revisión local sin autorización.

## Instalar y actualizar la aplicación

`user_data.sh` solo prepara Python 3.13 y pip. Esperar que termine cloud-init antes de
instalar. Se publica únicamente el código de `streamlit_app`, sin documentos ni credenciales.
Los comandos siguientes usan variables de PowerShell que el operador debe completar:

```powershell
$claveSSH = 'C:\ruta-fuera-del-repositorio\clave.pem'
$paqueteDashboard = Join-Path $env:TEMP 'fund-intelligence.tar.gz'
$configDashboard = Join-Path $env:TEMP 'fund-intelligence.env'
git archive --format=tar.gz --output=$paqueteDashboard HEAD streamlit_app
terraform -chdir=terraform_streamlit output -raw app_environment | Set-Content -Encoding ascii $configDashboard
scp -i $claveSSH $paqueteDashboard $configDashboard "ec2-user@${ipDashboard}:/tmp/"
ssh -i $claveSSH "ec2-user@$ipDashboard"
```

Revisar la huella SSH por un canal de confianza; no deshabilitar su comprobación.
En la sesión Linux de instalación o actualización:

```bash
sudo cloud-init status --wait
mkdir -p "$HOME/fund-release"
tar -xzf /tmp/fund-intelligence.tar.gz -C "$HOME/fund-release"
sudo install -m 644 /tmp/fund-intelligence.env /etc/fund-intelligence.env
sudo bash "$HOME/fund-release/streamlit_app/deploy/install.sh" "$HOME/fund-release"
sudo systemctl status fund-intelligence --no-pager
curl --fail http://127.0.0.1:8501/_stcore/health
```

El archivo `.env` generado contiene solo configuración pública de región/tabla/workgroup,
con `FUND_DEMO=0`. No añadir claves AWS ni perfiles. Boto3 usa el rol de la instancia.
El archivo git archive conserva scripts LF y evita incluir archivos locales no versionados.
Para una actualización, revisar y confirmar el código, generar/subir un archivo nuevo y
repetir el instalador. No hay actualización automática mediante pull ni tokens de GitHub.

El servicio usa un usuario sin login, no ejecuta Streamlit como root y limita las rutas
escribibles y memoria a 1500 MiB. Usa configuración de errores genéricos, protección XSRF
activa y telemetría desactivada. El instalador comprueba dependencias antes de copiar código;
no proporciona rollback automático si falla la instalación. Consultar logs por SSH:

```bash
sudo journalctl -u fund-intelligence -n 100 --no-pager
```

La URL tiene el formato `http://IP_PUBLICA:8501` y se facilita separadamente al profesor.
La IP puede cambiar al detener/arrancar; para obtener la dirección actual usar el
procedimiento de [arranque y parada](../docs/despliegue-operacion.md#arranque-y-parada-de-fund-intelligence),
sin confiar en un output Terraform almacenado antes del reinicio. Tras una actualización,
comprobar acceso, indicadores y exportación; las pruebas locales no sustituyen esa revisión.

## Detener y retirar después de la presentación

Para una pausa temporal, seguir el [procedimiento EC2](../docs/despliegue-operacion.md#arranque-y-parada-de-fund-intelligence)
sin deshabilitar systemd: la aplicación debe volver a arrancar con la instancia.
Solo para una retirada definitiva autorizada, deshabilitar el servicio por SSH:

```bash
sudo systemctl disable --now fund-intelligence
```

Detener no elimina el disco ni equivale a eliminar todos los costes. Para retirar los
recursos propios de esta raíz y su disco, revisar y confirmar:

```powershell
terraform -chdir=terraform_streamlit destroy
```

No ejecutar destroy en `terraform/`. La retirada no borra el bucket compartido, catálogo,
workgroup, documentos ni los resultados Athena ya escritos en el bucket. Esos resultados
se gestionan aparte por el responsable; no ampliar el rol EC2 para borrarlos.
El backend y su historial de estado también se conservan. Esta actualización documental
no ejecuta operaciones de parada ni de retirada.
