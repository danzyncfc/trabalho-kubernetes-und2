Conteinerização e Orquestração com Kubernetes

# Jogo de adivinhação no Kubernetes
A atividade da Unidade II consiste em migrar o jogo da Unidade I para o Kubernetes com K3D, permitir o acesso direto pela porta do *frontend* e configurar a escala automática do *backend* com o HPA. A entrega deve incluir os manifestos em `k8s/` e instruções para executar o jogo com as imagens publicadas no meu Docker Hub, sem recompilá-las.

Na Unidade I, usei o Docker Compose para executar o jogo de adivinhação. Configurei o NGINX para servir a interface em React e distribuir as chamadas entre duas instâncias do Flask, que compartilhavam o mesmo banco PostgreSQL. Um jogador escolhia uma palavra e recebia o identificador da partida. Com esse identificador, outro jogador tentava descobrir a palavra e recebia pistas sobre quantas letras estavam na posição correta ou na posição errada.

Na Unidade II, adaptei o [jogo da Unidade I](https://github.com/fams/guess_game/tree/2c15943) para o K3D. Mantive uma única porta de acesso e substituí as duas instâncias fixas do Flask por réplicas ajustadas conforme o uso de CPU.

## Arquitetura

![Arquitetura do jogo no K3D com React, NGINX, Flask, HPA e PostgreSQL](docs/architecture.svg)

Configurei o NGINX para servir o React e encaminhar as chamadas de `/api/` ao *Service* `backend:5000`, removendo o prefixo. Cada réplica do Flask consultava o mesmo PostgreSQL pelo *Service* `db:5432`. Mantive os três serviços internos e expus apenas o *frontend* por *port-forward*.
Em [k8s/game.yaml](k8s/game.yaml), usei um volume de 1 GiB para as partidas e a estratégia *Recreate* para o PostgreSQL. O volume foi preservado quando substituí o Pod. A exclusão do cluster local pode apagar os dados.
Configurei o *init container* para esperar o banco aceitar conexões. Na criação da tabela, usei um bloqueio transacional para evitar que duas réplicas executassem a inicialização ao mesmo tempo. Usei `/health` para verificar o processo e `/ready` para conferir o acesso à tabela.
Reservei 100 mCPU e 128 MiB por réplica do Flask, com limites de 500 mCPU e 384 MiB. Configurei o HPA para usar o *Metrics Server* do K3D e manter de duas a cinco réplicas, com alvo médio de 60% da CPU reservada e janela de 45 segundos para estabilizar a redução.

## Execução local
Usei Docker com contêineres Linux AMD64, K3D, kubectl e PowerShell 7. Para reproduzir a instalação, é preciso ter as portas 6550 e 8093 livres e executar os comandos abaixo na raiz do repositório, em uma nova sessão do PowerShell. Os comandos criam o cluster e isolam a configuração do kubectl nessa sessão.

(No Bash, com `mktemp`, as duas linhas de configuração do kubectl ficam `export KUBECONFIG="$(mktemp)"` e `k3d kubeconfig get guess-hub > "$KUBECONFIG"`, nessa ordem.)

```powershell
k3d cluster create guess-hub --api-port 127.0.0.1:6550 --kubeconfig-update-default=false --kubeconfig-switch-context=false --wait
$env:KUBECONFIG = [IO.Path]::GetTempFileName()
k3d kubeconfig get guess-hub | Set-Content $env:KUBECONFIG
kubectl get nodes
```
Publiquei as imagens do [*frontend*](https://hub.docker.com/r/danzyncfc/guess-game-frontend/tags) e do [*backend*](https://hub.docker.com/r/danzyncfc/guess-game-backend/tags) no Docker Hub com a etiqueta `2.0.0`. Em um cluster K3s novo, criado pelo K3D, o Kubernetes baixou as imagens diretamente do Docker Hub, sem compilação ou importação local.

Gerei a senha uma única vez por instalação. Configurei o banco e a aplicação para ler o mesmo *Secret*.

(No Bash, usei `kubectl create secret generic game-db --from-literal=password="$(openssl rand -hex 16 | tr -d '\r\n')"` para gerar a senha com o OpenSSL.)

```powershell
kubectl create secret generic game-db --from-literal=password=$([guid]::NewGuid().ToString('N'))
kubectl apply -f k8s/game.yaml
kubectl rollout status deployment/db --timeout=180s
kubectl rollout status deployment/backend --timeout=180s
kubectl rollout status deployment/frontend --timeout=180s
kubectl get pods,svc,pvc,hpa
kubectl port-forward svc/frontend 8093:80 --address 127.0.0.1
```
Para testar um palpite, basta abrir [o jogo](http://127.0.0.1:8093), criar uma partida e usar o identificador recebido. Para executar os comandos seguintes na mesma sessão, é preciso interromper o encaminhamento com Ctrl+C.

## Instalação alternativa com Helm

Preparei o [Chart](k8s/guess-game) com os mesmos componentes de [k8s/game.yaml](k8s/game.yaml). No [values.yaml](k8s/guess-game/values.yaml), defini as imagens, o nome do *Secret*, o tamanho do volume e os parâmetros do HPA.

Para instalar pelo Helm no mesmo cluster, os comandos abaixo usam um *namespace* separado, com senha e volume próprios. A porta 8094 permite testar essa instalação sem interromper o acesso à primeira.

(No Bash, o comando para criar o *Secret* nessa instalação é `kubectl -n guess-helm create secret generic game-db --from-literal=password="$(openssl rand -hex 16 | tr -d '\r\n')"`.)

```powershell
helm lint --strict k8s/guess-game
kubectl create namespace guess-helm
kubectl -n guess-helm create secret generic game-db --from-literal=password=$([guid]::NewGuid().ToString('N'))
helm install game k8s/guess-game -n guess-helm --wait --timeout 5m
kubectl -n guess-helm get pods,svc,pvc,hpa
kubectl -n guess-helm port-forward svc/frontend 8094:80 --address 127.0.0.1
```

Para repetir o teste de escalabilidade nessa instalação, basta acrescentar `-n guess-helm` após `kubectl` nos comandos da seção seguinte.

## Escalabilidade

Para verificar se o HPA ajustava automaticamente a quantidade de réplicas do *backend* conforme a demanda, simulei uma carga de requisições durante 60 segundos.

Antes de iniciar o teste, aguardei a primeira leitura de CPU pelo HPA. Assim, pude acompanhar o comportamento da aplicação em repouso, durante o aumento da demanda e após o encerramento da carga.

Para reproduzir o teste, os comandos abaixo permitem consultar as métricas, gerar a carga e acompanhar, na coluna *REPLICAS*, o aumento e a posterior redução da quantidade de réplicas. A observação pode ser encerrada com `Ctrl+C` após o retorno às duas réplicas iniciais.

(No Bash, o código Python fica entre aspas simples. A primeira linha do `kubectl run` termina em `python -c '` e a linha após `print(...)` contém apenas `'`. O código entre elas permanece igual.)

```powershell
kubectl top pods
kubectl get hpa
kubectl run game-load-paced --image=danzyncfc/guess-game-backend:2.0.0 --restart=Never --command -- python -c @'
import concurrent.futures, time, urllib.request
end = time.monotonic() + 60
def load(i):
    count = 0
    while time.monotonic() < end:
        with urllib.request.urlopen("http://frontend/api/health", timeout=4) as r:
            assert r.status == 200
            count += 1
        time.sleep(0.011)
    return count
with concurrent.futures.ThreadPoolExecutor(4) as pool:
    print(sum(pool.map(load, range(4))))
'@
kubectl get hpa -w
```

Os comandos abaixo mostram a contagem de respostas HTTP 200 e removem somente o gerador de carga.

```powershell
kubectl logs game-load-paced
kubectl delete pod game-load-paced
```

## Resultados

Confirmei a entrega do HTML e do JavaScript pelo NGINX. Criei uma partida com a palavra `teste` e conferi as respostas para palpites curtos, longos e corretos. Para `etste`, obtive três letras na posição correta e duas em posições trocadas. Um identificador inexistente retornou HTTP 404.

Recriei o Pod do PostgreSQL mantendo o mesmo volume. A partida anterior voltou a responder `Correct`. Reapliquei os manifestos em um *namespace* vazio do mesmo cluster, com outro volume e outra senha. Os quatro Pods iniciaram sem reinícios e consegui criar e acertar uma nova partida.

No teste sem intervalo entre chamadas, o HPA passou de duas para cinco réplicas e voltou a duas. O NGINX registrou quatro respostas HTTP 502 em 28242 requisições a `/api/health`.

Repeti o teste com quatro clientes simultâneos e intervalo de 11 ms entre as chamadas de cada cliente. Em 60 segundos, contei 17424 respostas HTTP 200 e nenhum erro. O HPA registrou 162% de utilização média em relação à CPU reservada, aumentou de duas para cinco réplicas e voltou a duas após a carga. O teste mediu a rota de saúde pelo NGINX, sem operações de banco.

### Validação com as imagens do Docker Hub

No cluster novo, conferi que os identificadores das imagens em execução coincidiam com os publicados na versão `2.0.0`. Instalei o jogo pelos manifestos e, em outro *namespace*, pelo Helm. Nas duas instalações, repeti os testes de palpites e de partida inexistente. Recuperei a mesma partida após substituir o Pod do PostgreSQL e confirmei que cada instalação manteve seu próprio volume. Também substituí um Pod do Flask em cada instalação e confirmei que o palpite correto continuou retornando `Correct` para a partida criada antes da troca.

| Instalação | Respostas HTTP 200 em 60 s com intervalo de 11 ms | Erros | Réplicas do Flask durante o teste |
| --- | ---: | ---: | --- |
| Manifestos | 17458 | 0 | 2 → 5 → 2 |
| Helm | 17399 | 0 | 2 → 5 → 4 → 2 |

Ao retirar o intervalo entre chamadas, o gerador de carga foi interrompido por erros HTTP 502. Em cada instalação, o NGINX registrou 28232 respostas HTTP 200 e quatro respostas HTTP 502 na rota `/api/health`.

## Versões

Docker Engine 29.9.2, K3D 5.9.0, Helm 4.3.3, K3s 1.35.5+k3s1, kubectl 1.36.1, Metrics Server 0.8.1, PostgreSQL 16.16, Python 3.12.16, Flask 3.0.3, Node.js 18.17.0, React 18.2.0 e NGINX 1.28.3.
