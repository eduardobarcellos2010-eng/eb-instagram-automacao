# EB Instagram Automação

A fonte oficial é automation/agenda.json na main. O catálogo fica em automation/posts.json.
O arquivo agenda.json na raiz é legado. Use GitHub Actions > Instagram EB na main (workflow `.github/workflows/instagram-queue.yml`).
Os segredos são IG_TOKEN e IG_USER_ID. Nunca os coloque no código.

- verificar consulta a conta sem postar. Mudanças no workflow ou no publicador também acionam essa consulta.
- agendar recebe um ID aprovado e horário futuro em YYYY-MM-DDTHH:MM (São Paulo).
- processar publica automaticamente no máximo um item aprovado e vencido. Não há publicação manual imediata.
- A fila é consultada a cada 15 minutos, aos minutos 08, 23, 38 e 53 UTC. O estado real do cron aparece no painel privado; não dependa da publicação automática enquanto ele indicar ausência de execução recente.
- Atrasos superiores a uma hora ficam em revisar_atraso. Falhas podem deixar revisar ou publicando.
  Confira primeiro o Instagram e os logs. Se publicado, registre media_id, published_at e status publicado.
  Somente após confirmar ausência e encerrar a execução, revise o conteúdo e ajuste o status para agendado com nova data futura e fuso explícito.
- Publicados e cancelados ficam bloqueados. Faça revisão editorial antes de agendar.
- Testes sem envio com python -B -m unittest test_instagram.
