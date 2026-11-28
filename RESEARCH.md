# Preparação offline — verificação técnica

A imagem é compatível com Raspberry Pi 3 Model B e 3 Model B+. A imagem oficial fixada continua a ser **Batocera 43.1 bcm2837, 2026-05-30**, com MD5 oficial `ff8a07428cab78579d54057e01214f17`. [Downloads oficiais](https://batocera.org/download_table) e [checksum oficial](https://mirrors.o2switch.fr/batocera/bcm2837/stable/last/batocera-bcm2837-43.1-20260530.img.gz.md5). A cache é verificada antes de preparar; alterações futuras de versão exigem nova inspeção, não uma atualização automática silenciosa.

## Formato e primeiro arranque confirmados na imagem real

O MBR da imagem descarregada contém FAT32 tipo `0x0c` a partir de 1 MiB (6 GiB) e userdata Linux tipo `0x83` a partir de 6145 MiB (512 MiB na origem). O [genimage.cfg da versão 43.1](https://github.com/batocera-linux/batocera.linux/blob/batocera-43.1/board/batocera/broadcom/bcm2837/genimage.cfg) corresponde a esse formato. A partição FAT inclui kernel, DTB do Pi 3B+, initrd e os SquashFS `boot/batocera` e `boot/rufomaculata`; ambos são preservados integralmente.

Foram extraídos os scripts **da imagem descarregada**, não apenas consultada a documentação:

- [S02resize 43.1](https://github.com/batocera-linux/batocera.linux/blob/batocera-43.1/board/batocera/fsoverlay/etc/init.d/S02resize): se `autoresize=true` estiver ativo, pode formatar um userdata de 256/512 MiB. Não é seguro simplesmente preencher a partição de origem e deixar esse sinalizador. A nossa solução usa userdata maior e **autoresize=false**, sem `format-internal` e com `sharedevice=INTERNAL`. Não depende de crescimento ou de um instalador de primeiro arranque. No modo compacto o resto do cartão fica por utilizar. A opção `--fill-card` aumenta previamente uma cópia no Mac, sem reativar este sinalizador.
- [S11share 43.1](https://github.com/batocera-linux/batocera.linux/blob/batocera-43.1/board/batocera/fsoverlay/etc/init.d/S11share): monta o userdata interno. Label `SHARE` e ext4 são preparados no Mac.
- [S12populateshare 43.1](https://github.com/batocera-linux/batocera.linux/blob/batocera-43.1/board/batocera/fsoverlay/etc/init.d/S12populateshare): conserva `system/batocera.conf` e `system/configs/emulationstation/es_settings.cfg` quando já existem. Continua a criar diretórios auxiliares e identidade da máquina. Não introduzimos `postshare.sh`, scripts destrutivos, serviços próprios ou tarefas de cópia repetidas.

## Porque não é necessária uma VM

macOS não monta ext4 nativamente, mas não é preciso montar para construir uma imagem. [e2fsprogs para macOS Intel](https://formulae.brew.sh/formula/e2fsprogs) oferece `mke2fs`, `e2fsck` e `debugfs`. O [mke2fs](https://man7.org/linux/man-pages/man8/mke2fs.8.html) cria um filesystem num **ficheiro**, e `-d` preenche-o com a árvore de dados. [mtools](https://formulae.brew.sh/formula/mtools) lê/escreve FAT32 num ficheiro com offset. Estas ferramentas foram instaladas e executadas neste Mac sem VM, FUSE, montagem de discos ou alterações da shell. O `7z` já existente inspeciona os SquashFS.

O builder copia a zona de boot original, desativa a formatação automática, cria um ext4 `SHARE` com os jogos/BIOS/configurações e ajusta apenas o tamanho da segunda partição MBR. O userdata é calculado com margem para metadados e saves, sem depender da capacidade anunciada no cartão. A capacidade mínima é o comprimento exato da imagem; a gravação recusa cartões com menos bytes e aceita maiores sem exigir tamanhos idênticos. Limites MBR são verificados. Não existe redução automática de partições para caber num cartão pequeno.

### Expansão opcional por cartão, antes da gravação

O [resize2fs](https://www.man7.org/linux/man-pages/man8/resize2fs.8.html) permite aumentar um ext4 desmontado, mas não altera por si a partição. Foi executado neste Mac sobre ficheiros regulares: o ensaio inicial cresceu de 32 para 96 MiB e preservou o conteúdo. A integração foi depois testada com imagens MBR/FAT32/ext4 e vários tamanhos de cartão simulados, incluindo um limite de grupo ext4, mantendo as ROM/BIOS artificiais e o hash do master original.

`flash.sh --fill-card` lê a capacidade real com diskutil, arredonda para baixo a MiB e constrói **uma cópia temporária**: extrai o userdata, verifica-o, aumenta o ficheiro, executa resize2fs, copia o boot sem o alterar e ajusta apenas o comprimento da segunda entrada MBR. A imagem final passa novamente por e2fsck, hashes de todos os ficheiros e hashes do arranque. Só depois é pedida a confirmação destrutiva; a identidade/capacidade do cartão é revalidada antes da escrita. O master compacto nunca é modificado, e a seleção de jogos mantém-se idêntica em todas as placas.

Fica menos de 1 MiB fora da imagem expandida; o espaço livre real é inferior ao tamanho da partição devido aos metadados ext4 e jogos. O relatório distingue estes valores. O método aumenta tempo de cópia/verificação e necessita de espaço temporário conservador no Mac (três vezes a imagem alvo, mais o payload e 1 GiB). Falta de espaço ou erro de filesystem interrompe o processo **antes de escrever no cartão**. O modo compacto continua disponível e é o padrão. Não há alteração de partições de um cartão já usado, nem scripts de expansão no Pi. A gravação e o arranque reais continuam por testar.

## Biblioteca, emuladores e comandos

Foi inspecionado `es_systems.cfg` dentro do sistema real e confirmadas as bibliotecas `.so` em `boot/rufomaculata`: `fceumm`, `snes9x`, `genesisplusgx`, `gambatte`, `fbneo` e `pcsx_rearmed`. Esses sistemas usam os mesmos cores em todos os cartões; os sistemas adicionais são descritos no fim deste documento. O tema Carbon também existe no sistema. A biblioteca comum mantém o catálogo anterior e candidatos multiplayer. Cada entrada de `config/games.json` tem `selected`; só as três provas começam selecionadas. `config/library.json` desativa `include_unlisted` por defeito. O inventário separa ficheiros encontrados, seleção, jogos incluídos, selecionados em falta e bloqueios; versões ambíguas exigem uma escolha em `files`. Não há inclusão implícita de todos os ficheiros. Arcades não validados são reportados e ficam fora do menu até identificar o romset compatível; [guia oficial de arcade](https://wiki.batocera.org/arcade).

[PCSX ReARMed](https://docs.libretro.com/library/pcsx_rearmed/) e [PS1 no Batocera](https://wiki.batocera.org/systems:psx): resolução nativa e melhorias pesadas desativadas. Os hashes BIOS do scanner são os publicados pela Libretro. A existência do core não prova desempenho perfeito de todos os títulos num Pi 3B+; alimentação, aquecimento e discos fornecidos ainda precisam de ensaio físico.

A imagem limita a entrada RetroArch a dois jogadores e multitap PS1 desativado; os dispositivos/índices ficam a cargo do Batocera. Não se inventam GUIDs nem mapas de botões. Foi inspecionado o `es_input.cfg` de origem: comandos usam `deviceGUID`, `pageup`/`pagedown` para os ombros, além dos restantes botões. A base real extraída contém **303 perfis de joystick**, incluindo famílias Microsoft/Xbox, Sony, 8BitDo e Logitech. A [documentação de mapeamento](https://wiki.batocera.org/configure_a_controller) confirma reconhecimento de comandos conhecidos; a [lista de comandos suportados](https://wiki.batocera.org/supported_controllers) descreve diferenças por ligação/modelo. Por isso, a primeira ação passa a ser ligar ambos por USB e testar, sem remapear se já funcionarem. Não se garante um modelo apenas pelo nome comercial. Um GUID comum pode permitir reutilizar o mesmo mapa em dois comandos, mas não certifica automaticamente ordem dos jogadores, firmware ou ligação física. [Configuração de comandos](https://wiki.batocera.org/configure_a_controller).

`import-controllers.py` lê o `es_input.cfg` de um cartão no Mac, usando **debugfs sem `-w`**, após confirmação de teste dos dois comandos. Não escreve no cartão. O mapa só entra em masters futuros se a configuração declarar a validação física e dois jogadores testados. Como ainda não há comandos disponíveis, esse modo está desativado; o fallback é o assistente/menu local do Batocera, sem rede nem terminal.

## Verificação executada e limites

O master é novamente lido depois da construção: duas entradas MBR nos índices corretos, início e tamanhos alinhados a MiB, ausência de sobreposição/gaps/truncagem, FAT32 com sectores de 512 bytes e label BATOCERA, boot.conf interno sem sinalizadores destrutivos, superbloco/label/tamanho ext4,
blocos ext4 de 4096 bytes, creator Linux, estado limpo e funcionalidades dentro da lista auditada. Foram comparados os superblocos de origem e gerado: o master usa um subconjunto conservador das funcionalidades presentes na origem, mais `huge_file`, suportado pelos kernels Linux modernos. Funcionalidades novas fora da lista são recusadas, em vez de presumir compatibilidade.

Os hashes de bootcode.bin, start.elf, fixup.dat, DTB do Pi 3B+, config.txt, cmdline.txt, kernel, initrd, identificação da placa e ambos os SquashFS são comparados com a imagem oficial. Verificam-se `arm_64bit=1`, kernel/initrd nos caminhos originais, placa bcm2837 e `dev=LABEL=BATOCERA`, pelo que o boot não depende de um PARTUUID novo ou do tamanho do cartão. Não se altera o firmware ou o sistema read-only.

A verificação inclui `e2fsck -fn`, extração via debugfs de **cada ficheiro do manifesto** e comparação SHA-256/tamanho. XML é validado a partir dos ficheiros realmente extraídos da imagem, e todas as entradas das listas de jogos têm de apontar para um ficheiro incluído. `system/glua-library.json` acompanha o cartão; o manifesto completo fica em `build/shared-manifest.json`. A imagem tem SHA-256 próprio, metadados de capacidade e bloqueio contra reconstrução durante a gravação.

Os testes incluem um ciclo FAT32 + ext4 real em ficheiros temporários no Mac, com ROM/BIOS artificiais claramente identificadas, teste de corrupção e verificações repetidas da mesma imagem. Nunca se usam essas fixtures no master de produção. A gravação física só ocorre depois de escolha explícita de um disco externo/removível, verificação de identidade/capacidade e confirmação textual; compara todos os bytes antes de ejetar. Os modos dry-run não escrevem em dispositivos.

**Ainda não verificado fisicamente:** gravação de cartão, arranque num Pi 3B+, comandos reais, modos multiplayer de cada edição, áudio/vídeo, desempenho e temperatura. O processo offline de construção está implementado e testado em ficheiros; o primeiro arranque real continua a exigir a checklist do README. Não foram fornecidas ROMs ou BIOS, pelo que a imagem atual não tem jogos. A aplicação, as três regras oficiais, o tema escuro, a administração e a base do torneio foram preservados.

## Sistemas adicionais GBA e Nintendo 64

O registo `es_systems.cfg` da imagem 43.1 confirma GBA com mGBA e N64 com Mupen64Plus standalone/Glide64mk2. Foi inspecionado diretamente o master em ficheiro: mGBA está em `boot/rufomaculata`, e o executável/lib/plugin Glide64mk2 do Mupen64Plus estão em `boot/batocera`. O builder passou a verificar esses componentes; nenhum binário é instalado ou descarregado nos Pis.

GBA aceita `.gba`, ZIP e 7z; `gba_bios.bin` é opcional no [mGBA](https://docs.libretro.com/library/mgba/) e o seu hash é validado quando fornecido. N64 usa ROMs descomprimidas `.z64`/`.n64`/`.v64`, conforme a [compatibilidade dos emuladores](https://wiki.batocera.org/systems:n64). O perfil conservador escolhe 640×480, 4:3, sem texturas HD, MSAA ou frameskip. Os nomes das opções foram confirmados no [gerador Mupen da versão 43.1](https://github.com/batocera-linux/batocera.linux/blob/batocera-43.1/package/batocera/core/batocera-configgen/configgen/configgen/generators/mupen/mupenConfig.py). Mapeamentos são os do Batocera para RetroPad; não existem testes físicos de comandos, de GBA, de N64 ou do desempenho multiplayer. Ambos os sistemas continuam sujeitos à seleção explícita e não acrescentam provas oficiais.

## Pi 3B e hotspot — 2026-11-13

A [página oficial de downloads](https://batocera.org/download) disponibiliza a imagem bcm2837 tanto para Pi 3B como 3B+. A imagem inspecionada contém ambos os DTB e firmware `brcmfmac43430-sdio.raspberrypi,3-model-b.*`; o builder verifica agora também o DTB do 3B. O [Pi 3B só tem Wi-Fi de 2,4 GHz](https://www.raspberrypi.com/documentation/computers/getting-started.html). A [Apple recomenda Maximizar compatibilidade](https://support.apple.com/en-us/119837) para dispositivos incompatíveis com o hotspot normal.

Foi inspecionado `etc/init.d/S08connman` dentro do SquashFS real 43.1: lê `/userdata/system/batocera.conf`, usa `wifi.enabled`, `wifi.ssid`, `wifi.key` e `wifi.country` e cria serviço ConnMan com `Autoconnect=true`. O fallback para `batocera-boot.conf` só existe se não houver configuração no userdata; por isso copiar as credenciais apenas para a FAT não atualiza os cartões já preparados. As credenciais ficam num ficheiro local ignorado e só entram na configuração gerada, sem PINs nem palavras-passe nos relatórios.

Foram gravados e verificados quatro cartões antes desta alteração, ainda sem Wi-Fi pré-configurado. A presença do firmware e a geração de configuração são verificações de software; associação real, alcance, DHCP e capacidade do hotspot para vários clientes continuam dependentes de ensaio físico.

## Capas preparadas no Mac

O scraper descarrega apenas PNG públicos de [Libretro thumbnails](https://github.com/libretro-thumbnails/libretro-thumbnails); não descarrega jogos ou BIOS nem exige conta. Índices e capas ficam em cache, com correspondência de título por sistema, aliases explícitos e preferência por versões comerciais/da região indicada. São respeitadas referências simbólicas do repositório, apenas para caminhos do índice conhecido. A preparação da imagem não faz pedidos de scraping: copia a cache validada por hash e acrescenta `image`/`thumbnail` aos gamelists. A imagem e o pacote de capas são verificados localmente; o aspeto no ecrã e a ligação real ao hotspot ainda precisam de teste no Pi.

## Perfil Pi 3: desempenho, vídeo, controlos e áudio

Foi inspecionado o sistema real 43.1: `snes9x_next_libretro.so` existe e identifica-se como **Snes9x 2010**; `es_systems.cfg` permite esse core. O perfil troca a seleção SNES anterior para este core, preservando as ROMs. [Documentação Snes9x 2010](https://docs.libretro.com/library/snes9x_2010/).

O `libretroConfig.py` real suporta `showFPS`, `video_threaded`, `integerscale`, `smooth`, `audio_latency` e opções `retroarch.*`. O `mupenConfig.py` 43.1 define `show_fps=4` (só velocidade) quando `showFPS` está ativo; os overrides `mupen64plus.*` só são lidos no ramo contrário. Por isso o perfil N64 usa `showFPS=0` com override nativo `Video-Glide64mk2.show_fps=7`. Não se aplica um contador de RetroArch a um emulador standalone.

Foi confirmado que `emulationstation-standalone` lê `es.resolution` de `batocera-boot.conf`. `max-1920x1080` apenas reduz resoluções maiores e não aumenta uma resolução baixa; por isso usa-se a resolução explícita `1920x1080`, sem alterar EDID ou firmware. Os jogos mantêm o limite de saída mais leve. [Vídeo no Batocera](https://wiki.batocera.org/display_issues).

O `batocera-audio` real usa PipeWire/Pulse, aceita dispositivos e perfis enumerados, e no bcm2837 a opção `auto` não escolhe explicitamente HDMI. O serviço limitado usa os próprios comandos oficiais para selecionar uma saída HDMI disponível e retirar mute, sem inventar nomes ALSA/Pulse. `S99userservices` exige nomes só com letras/números/underscore e lista `system.services` separada por espaços; o updater preserva os serviços existentes e acrescenta `glua_hdmi_audio` uma só vez.

As configurações e o updater são testados por software; melhoria real de FPS, som na TV, modo HDMI selecionado e controladores ainda não foram medidos fisicamente. O updater não cria imagens/backup nem altera ROMs/saves. Os logs pontuais disponíveis no cartão são lidos para detetar sinais de undervoltage/throttling sem os confundir com medições do Mac.
