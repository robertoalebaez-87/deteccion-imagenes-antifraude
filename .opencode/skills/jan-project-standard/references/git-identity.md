# Identidad Git y llaves SSH

Guía para configurar la identidad de Git y las llaves SSH por carpeta o por repositorio.

## Identidad por carpeta (incluida la recomendada)

En `~/.gitconfig`:

```ini
[includeIf "gitdir/i:C:/Users/<Usuario>/Desktop/deteccion-imagenes-antifraude/"]
    path = C:/Users/<Usuario>/.gitconfig-personal
```

En `~/.gitconfig-personal`:

```ini
[user]
    name = <Nombre>
    email = <correo@dominio>

[core]
    sshCommand = ssh -i C:/Users/<Usuario>/.ssh/id_ed25519 -o IdentitiesOnly=yes
```

## Generar y registrar la llave SSH

```bash
ssh-keygen -t ed25519 -C "correo@dominio"
```

1. Copia el contenido de `~/.ssh/id_ed25519.pub`.
2. En GitHub: **Settings → SSH and GPG keys → New SSH key**.
3. Pega la llave pública y guarda.

## Verificación

```bash
ssh -T git@github.com
# Debe responder: Hi <usuario>! You've successfully authenticated...
```

> No versiones llaves privadas (`*.key`, `*.pem`) ni el `.gitconfig-personal`.
