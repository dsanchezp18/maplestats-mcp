{smcl}
{* *! maplestats 0.6.20}{...}
{vieweralsosee "[D] import" "help import"}{...}
{vieweralsosee "[D] notes" "help notes"}{...}
{viewerjumpto "Pour commencer" "maplestats_fr##quick"}{...}
{viewerjumpto "Syntaxe" "maplestats_fr##syntax"}{...}
{viewerjumpto "Description" "maplestats_fr##description"}{...}
{vieweralsosee "" "--"}{...}
{vieweralsosee "Help in English" "help maplestats"}{...}
{viewerjumpto "Options" "maplestats_fr##options"}{...}
{viewerjumpto "Remarques" "maplestats_fr##remarks"}{...}
{viewerjumpto "Exemples" "maplestats_fr##examples"}{...}
{viewerjumpto "Résultats enregistrés" "maplestats_fr##results"}{...}
{title:Titre}

{phang}
{bf:maplestats} {hline 2} Données ouvertes canadiennes avec leur citation


{marker quick}{...}
{title:Pour commencer}

{pstd}Chercher des données par leur nom{p_end}
{phang}{stata `"maplestats find taux de chômage, lang(fr)"':. maplestats find taux de chômage, lang(fr)}{p_end}

{pstd}Voir de quoi se compose le tableau 14-10-0287{p_end}
{phang}{stata `"maplestats table 14-10-0287, lang(fr)"':. maplestats table 14-10-0287, lang(fr)}{p_end}

{pstd}En charger une série par le nom de ses membres{p_end}
{phang}{cmd:. maplestats table 14-10-0287, geographie(Québec) caract(Taux de chômage) type(Désaisonnalisées) from(2020m1) lang(fr) clear}{p_end}

{pstd}Mettre à côté le taux de change mensuel moyen{p_end}
{phang}{cmd:. maplestats boc usd=FXUSDCAD, from(2020m1) frequency(monthly) lang(fr) merge}{p_end}

{pstd}Citer les deux{p_end}
{phang}{cmd:. maplestats cite, lang(fr)}{p_end}

{pstd}Ou prendre un tableau entier de Statistique Canada et ne charger que les lignes voulues{p_end}
{phang}{cmd:. maplestats download 18-10-0004, geographie(Québec) produits(Ensemble) latest(24) lang(fr) clear}{p_end}


{marker syntax}{...}
{title:Syntaxe}

{pstd}{bf:Trouver des données}

{pstd}Chercher des tableaux de Statistique Canada et des séries de la Banque du Canada

{p 8 16 2}
{cmd:maplestats find} {it:mots} [{cmd:,} {cmd:lang(en}|{cmd:fr)}]

{pstd}Afficher les dimensions d'un tableau de Statistique Canada, ou tous les membres d'une
dimension

{p 8 16 2}
{cmd:maplestats table} {it:numéro} [{cmd:,} {cmd:members(}{it:dimension} [{it:mots}]{cmd:)}]

{pstd}{bf:Charger des séries chronologiques}

{pstd}D'un tableau de Statistique Canada, par le nom de ses membres

{p 8 16 2}
{cmd:maplestats table} {it:numéro}{cmd:,} {it:dimension}{cmd:(}{it:membre}{cmd:)} [...]
[{cmd:names(}{it:nouvelles_vars}{cmd:)} {it:options_séries} {it:options_get}]

{pstd}Des vecteurs de Statistique Canada ou des séries de la Banque du Canada, par leur code

{p 8 16 2}
{cmd:maplestats vector} [{it:nouvar}{cmd:=}]{it:vecteur} [[{it:nouvar}{cmd:=}]{it:vecteur} ...]
[{cmd:,} {it:options_séries} {it:options_get} {it:options_outil}]

{p 8 16 2}
{cmd:maplestats boc} [{it:nouvar}{cmd:=}]{it:série} [[{it:nouvar}{cmd:=}]{it:série} ...]
[{cmd:,} {it:options_séries} {it:options_get} {it:options_outil}]

{pstd}Les deux sortes de séries, par leur code; la commande distingue un vecteur d'un nom de la Banque

{p 8 16 2}
{cmd:maplestats series} [{it:nouvar}{cmd:=}]{it:vecteur_ou_série} [...]
[{cmd:,} {it:options_séries} {it:options_get} {it:options_outil}]

{pstd}{bf:Charger un tableau entier ou un résultat entier}

{p 8 16 2}
{cmd:maplestats table} {it:numéro}{cmd:, clear}

{p 8 16 2}
{cmd:maplestats download} {it:numéro_de_tableau} [{cmd:using} {it:fichier.zip}]
[{cmd:,} {it:dimension}{cmd:(}{it:membres}{cmd:)} [...] {opt latest(#)} {opt from(date)} {opt to(date)}
{opt date(date)} {opt year(numlist)} {opt month(numlist)} {opt qtr(numlist)}
{opt keep(noms)} {opt allvars} {opt tsset} {opt clear} {cmd:frame(}{it:nom}[{cmd:, replace}]{cmd:)}
{cmd:cache(}{it:dossier}[{cmd:, replace}]{cmd:)} {opt refresh} {cmd:lang(en}|{cmd:fr)}]

{p 8 16 2}
{cmd:maplestats download} {it:outil} [{cmd:,} {opt clear} {opt append} {opt merge}[{cmd:(}{it:...}{cmd:)}] {cmd:frame(}{it:nom}[{cmd:, replace}]{cmd:)}
{cmd:cache(}{it:dossier}[{cmd:, replace}]{cmd:)} {opt refresh} {it:options_outil}]

{pstd}{bf:Charger des fichiers de microdonnées à grande diffusion}

{pstd}Lister les enquêtes, en chercher une, afficher ses versions, ou ses variables sans la charger

{p 8 16 2}
{cmd:maplestats pumf} [{cmd:search} {it:mots} | {cmd:list} {it:enquête} | {cmd:describe} {it:enquête}]

{pstd}Charger les enregistrements d'une enquête, avec étiquettes ; sans date, la version la plus récente

{p 8 16 2}
{cmd:maplestats pumf} {it:enquête} [{it:if}] [{cmd:using} {it:fichier}]
[{cmd:,} {opt year(numlist)} {opt month(numlist)} {opt date(date)} {opt from(date)} {opt to(date)}
{opt latest(#)} {opt file(nom)} {opt keep(noms)} {opt repweights} {opt svyset} {opt nolabel} {opt clear}
{cmd:frame(}{it:nom}[{cmd:, replace}]{cmd:)} {cmd:cache(}{it:dossier}[{cmd:, replace}]{cmd:)} {opt refresh}
{cmd:lang(en}|{cmd:fr)}]

{pstd}{bf:Charger des données de toute autre source}

{pstd}Trouver un outil, afficher ses options et charger ses lignes

{p 8 16 2}
{cmd:maplestats search} {it:ce qu'il vous faut} [{cmd:,} {cmd:lang(en}|{cmd:fr)}]

{p 8 16 2}
{cmd:maplestats describe} {it:outil} [{cmd:,} {cmd:lang(en}|{cmd:fr)}]

{p 8 16 2}
{cmd:maplestats get} {it:outil} [{cmd:,} {it:options_get} {it:options_outil}]

{pstd}Dresser la liste des outils pour une question qui touche plusieurs sources

{p 8 16 2}
{cmd:maplestats plan} {cmd:"}{it:question}{cmd:"} [{cmd:,} {cmd:lang(en}|{cmd:fr)}]

{pstd}{bf:Dollars constants}

{pstd}Retirer l'inflation de variables en mémoire

{p 8 16 2}
{cmd:maplestats deflate} {it:vars} {ifin}{cmd:,} {opt base(date)}
[{opt gen:erate(nouvelles_vars)} {opt geography(nom)} {opt by(var)}
{opt timevar(var)} {opt cache(dossier)} {cmd:lang(en}|{cmd:fr)}]

{pstd}{bf:Citer et reproduire}

{pstd}Citer les sources des données en mémoire

{p 8 16 2}
{cmd:maplestats cite} [{cmd:,} {opt bibtex}
{cmd:saving(}{it:fichier}[{cmd:, replace}]{cmd:)} {cmd:lang(en}|{cmd:fr)}]

{pstd}Obtenir un script qui télécharge les mêmes données auprès de l'éditeur

{p 8 16 2}
{cmd:maplestats code} [{it:outil}] [{cmd:,} {opt script(nom)}
{cmd:saving(}{it:fichier}[{cmd:, replace}]{cmd:)} {it:options_outil}]

{pstd}Obtenir le résultat complet d'un outil en JSON

{p 8 16 2}
{cmd:maplestats raw} {it:outil} [{cmd:,}
{cmd:saving(}{it:fichier}[{cmd:, replace}]{cmd:)} {it:options_outil}]

{synoptset 28 tabbed}{...}
{synopthdr:options_séries}
{synoptline}
{synopt:{opt latest(#)}}les {it:#} dernières périodes; {opt last(#)} est équivalent{p_end}
{synopt:{opt from(date)}}la première période : {cmd:2020}, {cmd:2020q1}, {cmd:2020m1} ou {cmd:2020-01-31}{p_end}
{synopt:{opt to(date)}}la dernière période; la plus récente par défaut{p_end}
{synopt:{opt date(date)}}une seule période, comme {opt from()} et {opt to()} avec la même date{p_end}
{synopt:{opt year(numlist)}}des années entières : {cmd:2024}, {cmd:2020/2024} ou {cmd:2019 2024}{p_end}
{synopt:{opt month(numlist)}}avec {opt year()}, seulement ces mois : {cmd:11} ou {cmd:1/6}{p_end}
{synopt:{opt qtr(numlist)}}avec {opt year()}, seulement ces trimestres, de 1 à 4{p_end}
{synopt:{opt freq:uency(nom)}}{cmd:monthly}, {cmd:quarterly} ou {cmd:annual}, ou {cmd:m}, {cmd:q}, {cmd:a}{p_end}
{synopt:{opt long}}une ligne par série et par période ({cmd:table} et {cmd:vector}){p_end}
{synoptline}

{synopthdr:options_get}
{synoptline}
{syntab:Où vont les lignes (un seul choix)}
{synopt:{opt clear}}remplacer les données en mémoire{p_end}
{synopt:{opt append}}ajouter les lignes aux données en mémoire{p_end}
{synopt:{opt merge}}les joindre aux observations en mémoire, selon la date{p_end}
{synopt:{cmd:merge(}{it:type vars}[{cmd:,} {it:opts}]{cmd:)}}les fusionner comme le fait {helpb merge}{p_end}
{synopt:{cmd:frame(}{it:nom}[{cmd:, replace}]{cmd:)}}les mettre dans un autre cadre (frame){p_end}

{syntab:Quelles lignes}
{synopt:{opt all}}toutes les lignes qui correspondent, quand l'outil n'en renvoie qu'une partie ({cmd:get} seulement){p_end}

{syntab:Leur présentation}
{synopt:{opt wide}}une variable par série, une observation par période; {cmd:vector} et {cmd:boc} le font{p_end}
{synopt:{opt tsset}}déclarer la variable de temps, et celle de panel s'il y a plusieurs
séries; {cmd:vector} et {cmd:boc} le font{p_end}
{synopt:{opt timevar(nom)}}nommer la variable de temps{p_end}
{synopt:{opt allvars}}garder tous les champs, pas seulement les principaux; avec {cmd:vector}, ajoutez {opt long}{p_end}
{synopt:{opt rawdates}}garder les dates sous forme de texte{p_end}

{syntab:Nouvelle exécution}
{synopt:{cmd:cache(}{it:dossier}[{cmd:, replace}]{cmd:)}}garder le résultat dans un fichier et le
réutiliser{p_end}
{synoptline}


{marker description}{...}
{title:Description}

{pstd}
{cmd:maplestats} charge des données ouvertes canadiennes dans Stata, accompagnées de
leur citation. Les données viennent de Statistique Canada, de la Banque du Canada, de
la SCHL, d'organismes provinciaux et de portails municipaux.

{marker serveur}{...}
{pstd}
{bf:Commandes qui ont besoin du serveur MapleStats.} Les données de Statistique Canada, de la
Banque du Canada et du portail sur le logement de la SCHL viennent directement de l'éditeur. Ces
commandes fonctionnent donc même si le serveur est en panne : {cmd:table}, {cmd:download} avec un
numéro de tableau, {cmd:vector}, {cmd:boc}, {cmd:series}, {opt merge}, {cmd:deflate} et {cmd:cite},
ainsi que {cmd:get}, {cmd:download}, {cmd:describe} et {cmd:raw} avec les outils
que {cmd:table}, {cmd:vector} et {cmd:boc} utilisent, et avec {cmd:cmhc_get_table_data},
{cmd:cmhc_get_table_options}, {cmd:cmhc_list_categories}, {cmd:cmhc_list_provinces},
{cmd:cmhc_list_metropolitan_areas} ou {cmd:cmhc_get_methodology}. Celles-ci ont besoin du serveur
public MapleStats ({browse "https://maplestats.danielstats.io/fr/"}) : {cmd:find}, {cmd:search},
{cmd:plan}, {cmd:code}, ainsi que {cmd:get}, {cmd:download}, {cmd:describe} et {cmd:raw} avec
tout autre outil, dont ceux des fichiers Excel de la SCHL (outils {cmd:cmhc_dt_}) et de toutes les
autres sources.

{pstd}
Pour Statistique Canada et la Banque du Canada, {cmd:maplestats find} cherche des données
par leur nom, {cmd:maplestats table} charge les séries d'un tableau par le nom de ses
membres, et {cmd:maplestats vector} et {cmd:maplestats boc} chargent des séries par leur
code.

{pstd}
Un ou plusieurs {it:outils} lisent chacune des autres sources, et chaque outil a ses propres
options. Trouvez un outil avec {cmd:maplestats search}, qui
donne les descriptions des outils en anglais, affichez ses options avec
{cmd:maplestats describe} et chargez ses lignes avec {cmd:maplestats get}.

{pstd}
{cmd:maplestats} exige Stata 17 ou une version plus récente et une connexion Internet. Elle a
été testée avec Stata 18 pour Windows. La
commande utilise la version de Java fournie avec Stata : il n'y a rien d'autre à
installer.


{marker download}{...}
{title:maplestats download}

{pstd}
Avec un numéro de tableau, {cmd:download} obtient le fichier que Statistique Canada publie pour le
tableau entier, le garde dans un dossier et ne charge dans Stata que les lignes et les variables
demandées. Le fichier est lu une ligne à la fois : les lignes écartées ne prennent pas de mémoire. Le
dossier est celui de {cmd:cache()}, sinon {cmd:MAPLESTATS_CACHE}, sinon {cmd:maplestats_tables} dans
votre dossier PERSONAL. Le fichier resert jusqu'à ce que vous ajoutiez {opt refresh} (ou
{cmd:cache(}{it:dossier}{cmd:, replace)}); la commande en donne la date.

{pstd}
Les membres se choisissent comme avec {cmd:maplestats table}. Une dimension non nommée garde
{it:tous} ses membres (alors que {cmd:table} prend le total). {opt latest(#)} garde les # dernières
périodes. Les variables sont {cmd:date}, une par dimension, {cmd:vector_id}, {cmd:value},
{cmd:unit}, {cmd:scale} et {cmd:status}; {opt allvars} ajoute les autres colonnes du fichier et
{opt keep(noms)} ne garde que les variables nommées. Avec un numéro de tableau, {cmd:download}
accepte {opt clear} ou {opt frame()}, mais pas {opt append} ni {opt merge} : {cmd:maplestats table}
les accepte. Les valeurs sont telles que publiées :
{cmd:scale} dit si elles sont en milliers, etc. {cmd:status} contient les indicateurs de qualité
({cmd:E} à utiliser avec prudence, {cmd:F} trop peu fiable, {cmd:x} confidentiel, {cmd:..}
indisponible). {opt tsset} déclare le panel; il lui faut des dates, de sorte qu'il s'arrête sur un
tableau dont les périodes restent du texte, comme les exercices financiers.

{pstd}
Statistique Canada répond à certains réseaux par un captcha, qu'une personne avec un navigateur peut
seule passer. La commande ne le contourne pas : elle le dit et donne l'adresse du fichier.
Téléchargez-le avec votre navigateur, puis tapez {cmd:maplestats download} {it:numéro} {cmd:using}
{it:fichier.zip} (entre guillemets si le chemin contient des espaces).

{pstd}
Avec le nom d'un outil, comme {cmd:cmhc_get_table_data} ou {cmd:ckan_read_resource},
{cmd:download} équivaut à {cmd:maplestats get} avec {opt all} et {opt cache()} : toutes les pages de
l'outil sont lues puis conservées (au plus 60 appels : un très grand fichier n'est donc pas complet,
et la commande dit combien de lignes manquent), pour que la prochaine exécution ne les télécharge pas
de nouveau.


{marker pumf}{...}
{title:maplestats pumf}

{pstd}
{cmd:maplestats pumf} charge le fichier de microdonnées à grande diffusion d'une enquête depuis
Statistique Canada, ou depuis son dépôt dans Borealis : une observation par personne, ménage ou voyage,
avec les étiquettes du dictionnaire du fichier. {cmd:maplestats pumf} seul liste les enquêtes par nom
court : {cmd:lfs} est l'Enquête sur la population active, {cmd:cis} l'Enquête canadienne sur le revenu,
{cmd:census} le recensement. Il nomme aussi les enquêtes qu'il ne charge pas encore.

{pstd}
Sans date, la version la plus récente se charge, et la commande qui charge plus tard cette même version
est affichée. {opt year(2019/2022)} charge plusieurs versions, l'une sous l'autre, avec leur {cmd:date} ;
avec {cmd:lfs}, mensuelle, {cmd:year(2020/2024) month(3 9)} charge chaque mois de mars et de septembre.
{opt latest(#)} charge les # dernières. Les poids ne sont pas rajustés : chaque version totalise sa
population entière. La commande dit quels codes ont une autre étiquette dans une autre version, et
quelles variables manquent à certaines versions.

{pstd}
{opt keep(noms)} ne charge que ces variables et accepte {cmd:*} et {cmd:?} ; le poids principal, les
identifiants et la date de l'enquête se chargent toujours. {opt file(nom)} choisit un autre fichier de
l'enquête, comme {cmd:file(hierarchical)} du recensement. {opt repweights} charge aussi les poids de
répliques. {opt svyset} déclare le poids et, avec {opt repweights}, les poids de répliques d'une enquête
dont maplestats a vérifié le guide ; sinon il dit que les erreurs types ignorent le plan de sondage.
{opt nolabel} omet les étiquettes de valeurs.

{pstd}
Les codes d'absence de réponse, comme 99,6 pour un enchaînement valide, se chargent comme les nombres
qu'ils sont : la commande nomme les montants qui en contiennent et donne le {helpb mvdecode} qui les rend
manquants.

{pstd}
Les fichiers sont conservés dans {cmd:maplestats_tables} de votre dossier PERSONAL, ou dans
{opt cache(dossier)} ; {opt refresh} les télécharge de nouveau. Certains sont gros : {opt keep()} rend le
recensement de 2021 beaucoup plus rapide. Si l'éditeur répond par un captcha, téléchargez le fichier avec
votre navigateur et tapez {cmd:maplestats pumf} {it:enquête} {cmd:using}
{it:fichier}{cmd:, year(}{it:année}{cmd:)}.


{marker options}{...}
{title:Options}

{phang}
{it:dimension}{cmd:(}{it:membre}{cmd:)} choisit les membres d'une dimension du tableau.
{cmd:maplestats table} {it:numéro} affiche les deux. Tapez le nom d'un membre, le début
d'un de ses mots si aucun autre membre ne l'a, son numéro ou l'abréviation postale d'une
province : {cmd:geographie(Québec)}, {cmd:geographie(6)}, {cmd:geographie(QC)}. Pour en choisir
plusieurs, mettez chacun entre guillemets ou tapez leurs numéros :
{cmd:geographie("Québec" "Ontario")}, {cmd:geographie(6 7)}. {cmd:_all} les prend tous. Le nom d'une dimension
s'abrège aussi, comme dans {cmd:geo(Québec)}, et s'écrit en français ou en anglais. Une
dimension omise prend son total, et la commande dit de quel membre il s'agit; s'il n'y a pas
de total, elle vous demande de choisir. Un appel charge jusqu'à 300 séries.
Sans aucune dimension, {cmd:maplestats table} {it:numéro}{cmd:, clear} charge le
tableau entier, une ligne par série et par période, comme {cmd:maplestats download} {it:numéro}{cmd:, clear}.
Les options permises sont alors celles de période, {opt frame()}, {opt allvars}, {opt tsset},
{opt cache()} et {opt refresh}. Celles qui portent sur des séries, comme {opt merge}, {opt append},
{opt names()}, {opt wide} et {opt frequency()}, demandent des membres.

{phang}
{cmd:names(}{it:nouvelles_vars}{cmd:)} nomme les variables de {cmd:maplestats table},
{cmd:vector} et {cmd:boc}, une par série : {cmd:names(qc on)} ou {cmd:names(taux1-taux3)}.
Sans cette option, celles d'un tableau portent le nom des membres qui les distinguent. Avec
{opt long}, {cmd:maplestats table} prend un seul nom, celui de la variable qui contient les valeurs.

{phang}
{cmd:members(}{it:dimension} [{it:mots}]{cmd:)} affiche tous les membres d'une dimension, ou
ceux qui contiennent les mots : {cmd:members(produits gaz)}.

{phang}
{it:options_outil} désigne les arguments propres à l'outil, écrits comme des options de
Stata : {cmd:series_names(FXUSDCAD) recent(12)}. Dans une liste, séparez les éléments par
des espaces et mettez entre guillemets ceux
qui contiennent une espace : {cmd:geographies("British Columbia" Alberta)}. Si
{cmd:maplestats describe} indique qu'une option accepte une chaîne ({cmd:string}) ou une
liste, mettez chaque élément entre
guillemets : {cmd:province("Alberta" "New Brunswick")}. Une option vrai ou faux s'écrit
{cmd:option(true)} ou {cmd:option(false)}; {cmd:option} seul équivaut à vrai. Quelques
outils acceptent un objet ou une liste JSON, à saisir en JSON.

{phang}
{opt clear} permet aux nouvelles lignes de remplacer des données non enregistrées en
mémoire. Si l'appel échoue, les données en mémoire sont conservées.

{phang}
{opt all} charge toutes les lignes qui correspondent. Beaucoup d'outils renvoient une
première page, par exemple 50 lignes sur 2 383, et la commande le dit en rouge. Avec
{opt all}, elle demande des pages plus grandes, l'une après l'autre, jusqu'à 60. Un outil
sans pages donne ce qui tient dans une réponse, et la commande dit combien de lignes manquent.
Si la source tombe en panne avant la dernière page, la commande s'arrête au lieu de donner une
partie des lignes.

{phang}
{it:nouvar}{cmd:=} nomme la variable d'une série : {cmd:chomage=v2062815}. Sans nom, elle
s'appelle {cmd:v2062815}, ou {cmd:fxusdcad} pour une série de la Banque du Canada.

{phang}
{opt last(#)}, {opt from(date)} et {opt to(date)} choisissent les périodes. Une année, un
trimestre ou un mois commence à son premier jour dans {opt from()} et finit à son dernier
dans {opt to()}. Un point laisse un côté ouvert : {cmd:from(.)} charge toutes
les périodes. {cmd:tm(2020m1)} et {cmd:2020/01/31} conviennent aussi. Sans ces options, la
série se charge en entier ou, avec {opt merge}, sur les périodes des données en mémoire.
Beaucoup de séries entières peuvent prendre une minute ou plus. Avec {cmd:frequency()},
{cmd:maplestats boc} compte des mois, des trimestres ou des années entiers, jusqu'au dernier
qui est terminé.

{phang}
{opt year()}, avec {opt month()} ou {opt qtr()} pour une partie de chaque année, choisit les périodes selon
le calendrier : {cmd:year(2020/2024) month(11)} garde cinq mois de novembre. Utilisez soit ces options,
soit {opt date()}, soit {opt from()} et {opt to()}, soit {opt latest()}. {opt month()} demande des données mensuelles ou
plus fréquentes, et {opt qtr()} des données trimestrielles ou plus fréquentes; {opt qtr()} garde tous les mois
ou les jours de ses trimestres.

{phang}
{opt merge} donne à chaque observation en mémoire la valeur de sa période, sans ajouter
d'observations; cela vaut pour une série chronologique comme pour un panel. Sans
{opt last()} ni {opt from()}, elle demande les périodes que couvrent les données en mémoire.
La jointure se fait sur la variable de temps que {helpb tsset} a déclarée, sinon sur une
variable appelée {cmd:date}, {cmd:day}, {cmd:week}, {cmd:month}, {cmd:quarter} ou {cmd:year},
si elle compte les mêmes périodes que les nouvelles lignes; {opt timevar(nom)} en choisit une
autre, comme la variable de mois de données quotidiennes. La commande dit quelle variable
elle a utilisée et combien d'observations ont leur période. Si les données ont déjà une
variable du nom de la nouvelle, elle s'arrête : nommez la nouvelle série.

{phang}
{opt long merge}, avec {cmd:maplestats table}, joint un panel à un panel : la jointure se
fait sur la date et sur les dimensions à plusieurs membres, comme {cmd:geographie}, ou dont
le membre tapé figure parmi d'autres dans les données en mémoire. Les
données en mémoire doivent avoir une variable texte du même nom, avec les noms du tableau;
la commande énumère ceux pour lesquels elle n'a pas de lignes, et s'arrête quand
votre variable qui contient le membre tapé porte un autre nom; sans {opt long}, elle avertit que
chaque ligne reçoit les mêmes valeurs. La nouvelle variable porte le
nom donné dans {opt names()}, sinon celui du membre tapé.

{phang}
{cmd:merge(}{it:type vars}[{cmd:,} {it:options}]{cmd:)} fusionne comme le fait
{helpb merge}, sans la partie {cmd:using} :
{cmd:merge(1:1 month, keep(match) nogenerate)}. La variable de temps des nouvelles lignes
prend le nom que vous y indiquez. Une variable numérique {cmd:year} n'a pas besoin d'un
format de date. Les deux formes s'arrêtent quand un côté compte des mois
et l'autre des trimestres ou des jours : chargez les deux à la même fréquence, par exemple
avec {cmd:frequency(monthly)}. Elles gardent les valeurs en mémoire d'une variable commune
aux deux. Sans {opt last()} ni {opt from()}, {cmd:merge()} charge la série entière, et les
périodes absentes des données en mémoire deviennent de nouvelles observations, sauf avec
{cmd:keep(master match)}; {opt merge} sans parenthèses ne demande que les périodes en mémoire. Si {cmd:assert()} échoue, les données fusionnées restent en mémoire, comme avec
{helpb merge}.

{phang}
{opt append} ajoute les lignes sous les données en mémoire, comme le fait {helpb append}.
Elles prennent la forme des données en mémoire, une variable par série ou une ligne par série
et par période; {opt wide} et {opt long} choisissent. Redonnez son nom à une série pour la
continuer. Si les données en mémoire sont datées et que les nouvelles lignes comptent d'autres
périodes, comme des trimestres sous des mois, la commande s'arrête; {opt timevar(nom)} met les
nouvelles dates dans leur propre variable. Sans données en mémoire, elle les charge comme le
fait {opt clear} : une boucle peut donc commencer par elle.
Les périodes que la même série a déjà en mémoire sont laissées de côté, et les valeurs en
mémoire restent : la commande dit combien, et combien l'éditeur a modifiées depuis. Une
période qui n'a pas de valeur de la série en mémoire prend la nouvelle, si les données sont une
simple série chronologique : ni panel, ni période répétée, ni variable de votre cru. Sinon,
elle est ajoutée dans une nouvelle ligne. Dans une
variable qui contient plusieurs séries, ou avec les lignes d'autres sources, rien n'est laissé
de côté, et la commande dit quand des lignes ou des dates se répètent. Rien n'est laissé de
côté non plus dans une variable par série dont les valeurs ont changé depuis que
{cmd:maplestats} les a chargées, par exemple avec {helpb append} ou {helpb drop} de Stata :
elle peut contenir une autre série, et la commande le dit. Elle le dit aussi quand les valeurs
de données {opt long} ont changé.

{phang}
{cmd:frame(}{it:nom}[{cmd:, replace}]{cmd:)} met les lignes dans un nouveau
{help frames:cadre} et laisse le cadre courant tel quel.

{phang}
{opt wide} donne une variable par série ({cmd:v2062810}) et une observation par période. L'étiquette
indique ce qui distingue chaque série, et le titre complet se trouve dans les
{help notes} de la variable. Les valeurs assorties d'un indicateur de qualité, comme
« à utiliser avec prudence », sont affichées et gardées dans les notes.

{phang}
{opt long} garde une observation par série et par période, avec le titre, l'unité et les
indicateurs de qualité de la série comme variables. Avec {cmd:maplestats table}, les
numéros de vecteur ont pour étiquettes de valeurs les noms des membres, que montrent les
graphiques et les tableaux.

{phang}
{opt tsset} exécute {helpb tsset} pour vous. Une variable de panel de type texte est
d'abord encodée, dans {it:nom}{cmd:_no}.

{phang}
{cmd:cache(}{it:dossier}[{cmd:, replace}]{cmd:)} enregistre le résultat dans
{it:dossier} et l'y relit la prochaine fois que vous demandez le même outil avec les mêmes
options : le fichier do s'exécute alors sans connexion et donne les mêmes chiffres. {cmd:replace}
télécharge le résultat de nouveau. {cmd:global MAPLESTATS_CACHE}
{it:dossier} fait de même pour chaque {cmd:get}. Chaque serveur a ses propres résultats. Un résultat enregistré ne change pas
quand l'éditeur révise ses données. Un résultat auquel il manque une série n'est pas enregistré :
la commande la redemande la fois suivante.

{phang}
{opt base(date)} est l'année, le trimestre ou le mois dont {cmd:maplestats deflate} donne
les dollars : {cmd:2020}, {cmd:2020q1} ou {cmd:2020m1}; {cmd:2020h1} est un semestre. Chaque valeur est multipliée par
l'Indice des prix à la consommation d'ensemble moyen de la base (tableau 18-10-0004, non
désaisonnalisé) et divisée par la moyenne de sa propre période : le mois, le trimestre, le
semestre ou l'année que la valeur couvre, selon la source, même quand les dates comptent des
jours; un jour ou une semaine prend l'indice de son mois, et la valeur d'une série publiée
tous les quelques ans celui de son année. C'est vous qui décidez quoi
déflater : {cmd:deflate} ne refuse jamais une variable pour ce qu'elle mesure, et c'est à
vous de nommer des montants en dollars canadiens courants. Il affiche un avertissement,
gardé dans les notes de la nouvelle variable, quand l'unité, les membres ou le titre du
tableau disent que la série est déjà en dollars constants ou un volume, ou n'est pas un
montant d'argent (un pourcentage, un indice, un dénombrement, un ratio), quand le nom de la
variable finit par {cmd:_real}, et quand l'unité est inconnue, comme pour les variables que
maplestats n'a pas chargées de Statistique Canada ou de la Banque du Canada. Ces
avertissements ne sont pas exhaustifs : les montants en dollars américains, comme ceux du
tableau 10-10-0127, n'en ont pas. {cmd:deflate} s'arrête sur une variable qui contient des
séries de fréquences différentes ; {cmd:if} permet de s'en tenir à une seule. Les valeurs d'un exercice financier ou d'une année scolaire sont
divisées par l'indice de l'année civile de leur date, avec un avertissement. Les nouvelles variables s'appellent {it:var}{cmd:_real}, ou ce que dit
{opt generate()}. L'indice est celui du Canada, à moins que {opt geography()} ne nomme un
autre lieu du tableau ou que {opt by()} ne donne une variable texte avec le lieu de chaque
observation; la commande dit quand les valeurs portent sur un autre lieu que le Canada.
Une période sans indice complet, comme l'année en cours, est manquante, et la commande la
nomme. Elle s'arrête s'il ne reste ainsi aucune valeur. La date est la variable déclarée par {helpb tsset},
sinon la première de {cmd:date}, {cmd:day}, {cmd:month}, {cmd:quarter} et {cmd:year} qui a
un format de date; {opt timevar(nom)} en choisit une autre, et la commande dit laquelle elle
a utilisée.

{phang}
{opt bibtex} écrit la sortie de {cmd:maplestats cite} sous forme d'entrées BibTeX.

{phang}
{opt script(nom)} est le langage du script de {cmd:maplestats code}, qui sans nom d'outil
télécharge de nouveau les données en mémoire, si un seul appel les a chargées : {cmd:stata} (par défaut), {cmd:r},
{cmd:python}, {cmd:julia}, {cmd:sas} ou {cmd:excel}. Il ne crée pas les variables de
{cmd:maplestats deflate}, et la commande le dit.

{phang}
{cmd:saving(}{it:fichier}[{cmd:, replace}]{cmd:)} écrit le script ou le JSON dans un
fichier plutôt que dans la fenêtre des résultats.

{phang}
{cmd:lang(en}|{cmd:fr)} demande les textes en anglais ou en français, qu'ils viennent des
données ou de la commande. Tous les outils acceptent cette option. {cmd:global MAPLESTATS_LANG fr}
fait du français la langue par défaut.


{marker remarks}{...}
{title:Remarques}

{pstd}
{bf:Lignes.} Les lignes du résultat, ou sinon sa plus longue liste, deviennent les
observations. Un message en rouge signale un montant répété sur plusieurs lignes. Quand un outil
renvoie plusieurs séries, chaque observation de chaque série forme une ligne et porte les
champs propres à sa série. Pour les séries de Statistique Canada, seuls les principaux
champs sont gardés; {cmd:r(dropped)} nomme les autres et {opt allvars} les conserve. Une
série qui n'a pas pu être lue est signalée en rouge et dans les {help notes};
{cmd:r(n_failed)} en donne le nombre. Les noms de variables sont mis en minuscules, avec
des traits de soulignement. Les étiquettes donnent le titre et l'unité de la série quand
la source les fournit, et sinon le nom du champ.

{pstd}
{bf:Valeurs calculées.} Avec {cmd:transform()} ou {cmd:frequency()}, {cmd:value} contient la
valeur calculée par MapleStats et {cmd:level}, le niveau dont elle est tirée. {cmd:transform()}
accepte {cmd:diff}, {cmd:pct_change}, {cmd:yoy_diff}, {cmd:yoy_pct_change}, {cmd:annualized_pct_change},
{cmd:index} (avec {cmd:index_base(2020)}) ou {cmd:moving_average} (avec {cmd:window(3)}).
{cmd:frequency()} accepte {cmd:monthly}, {cmd:quarterly} ou {cmd:annual}, et {cmd:aggregation()}
précise comment : {cmd:average}, {cmd:sum} ou {cmd:end_of_period}. Ces options s'emploient aussi avec
{cmd:maplestats table}. Les notes donnent la formule. {cmd:maplestats raw} fournit aussi les valeurs publiées.

{pstd}
{bf:Types.} Les nombres sont numériques, vrai et faux deviennent 1 et 0, et tout le reste
est une chaîne de caractères. Les jours, mois, trimestres et années deviennent des dates
Stata ({cmd:%td}, {cmd:%tm}, {cmd:%tq}, {cmd:%th}, {cmd:%ty}) quand toutes les valeurs d'une variable
en sont. Les exercices financiers comme 2025-26 et les heures restent des chaînes.
{cmd:maplestats vector} et {cmd:maplestats boc} appellent la variable de temps {cmd:date},
quoi qu'elle compte, sauf si {opt timevar()} la nomme. Une variable sans
valeur sur aucune ligne est numérique et manquante.

{pstd}
{bf:Citations.} La source se trouve dans {cmd:r(citation)} et dans les {help notes} du jeu
de données, que {cmd:save} conserve dans le fichier {cmd:.dta}. Lisez-les avec
{cmd:notes}, ou sous forme de liste pour un article avec {cmd:maplestats cite}, qui couvre
aussi les lignes ajoutées ou fusionnées.

{pstd}
{bf:Dossiers de reproduction.} Certaines commandes ont besoin que le serveur
MapleStats soit en service (voir {help maplestats_fr##serveur:lesquelles}), et les éditeurs
révisent leurs données. Pour un dossier de reproduction, joignez le dossier de {cmd:cache()} ou
utilisez {cmd:maplestats code}, qui écrit un fichier do s'adressant directement à
l'éditeur. Beaucoup de ces fichiers do lisent les données au moyen de l'intégration de
Python à Stata et exigent Python avec les modules que la commande énumère
({cmd:r(packages)}); voir {helpb python}. Ils commencent par {cmd:clear all}, et certains
noms de variables diffèrent de ceux de {cmd:maplestats get}.

{pstd}
{bf:Limites.} Les outils renvoient un nombre limité de lignes ou de périodes, à moins que
vous n'en demandiez plus. Quand un résultat est tronqué, la commande le dit en rouge et
l'enregistre dans {cmd:r(limits)}; ce sont les périodes les plus anciennes qui manquent.
Une ligne qui commence par Note, par exemple sur des périodes après celles demandées, ne
signale pas de lignes manquantes.
{cmd:maplestats table} et {cmd:maplestats vector} demandent un long résultat en plusieurs
parties : leur résultat arrive en entier; avec {cmd:transform()} ou {cmd:frequency()}, une seule série
très longue peut encore être tronquée. Le serveur refuse un client qui envoie trop de requêtes en
une minute : demandez plusieurs séries en un seul appel plutôt que de faire une boucle. Les
requêtes aux éditeurs suivent un rythme fixe : beaucoup d'appels de suite peuvent attendre quelques
secondes.

{pstd}
{bf:Réglages.} Pour utiliser votre propre serveur MapleStats, donnez son adresse à
{cmd:global MAPLESTATS_URL} et, s'il en exige un, son jeton à
{cmd:global MAPLESTATS_TOKEN}. Des variables d'environnement du même nom fonctionnent
aussi et gardent le jeton hors de vos journaux. Vos réglages de mandataire (proxy) dans
Stata ({helpb netio}) s'appliquent; un mot de passe de mandataire et un jeton ne peuvent
pas servir ensemble.

{pstd}
{bf:Confidentialité.} Pour les données de Statistique Canada, de la Banque du Canada et du
portail sur le logement de la SCHL, la commande envoie à l'éditeur le tableau, la série, le lieu et la
période demandés, et rien à MapleStats. Avec les commandes qui
{help maplestats_fr##serveur:ont besoin du serveur}, votre texte de recherche, les noms d'outils et les
options sont envoyés au serveur MapleStats, qui transmet à l'éditeur ce dont il a besoin. Les valeurs
et les observations en mémoire ne sont jamais envoyées; avec {cmd:merge} sans période, ou
avec {cmd:deflate}, leurs première et dernière dates sont envoyées comme période à obtenir.
Les options sont aussi enregistrées dans les notes et
les caractéristiques du jeu de données : vérifiez {cmd:notes} avant de partager un
fichier. Voir {browse "https://maplestats.danielstats.io/fr/privacy.html"}.

{pstd}
{bf:Mise à jour.} Tapez {cmd:ado update maplestats, update}. Les nouveaux outils et les
nouvelles sources de données du serveur n'exigent pas de mise à jour.

{pstd}
{bf:Codes de retour.} 4 : données non enregistrées en mémoire, sans {cmd:clear}. 109 : {opt tsset} a trouvé des périodes en texte, comme des
exercices financiers. 110 : le cadre existe, sans {cmd:replace}. 111 : {opt merge} ne trouve en
mémoire aucune variable de temps qui compte les mêmes périodes. 198 : une option est erronée ou manquante. 459 :
plusieurs lignes ont la même date. 498
: l'outil a signalé une erreur, et le message dit comment corriger l'appel. 602 : le
fichier existe, sans {cmd:replace}. 603 : le fichier n'a pas pu être lu ou écrit. 677 : le
serveur ou l'éditeur est injoignable, ou le serveur a refusé la requête. 900 : le résultat a plus de variables que
{helpb maxvar} ne le permet. 2000 : l'outil n'a rien trouvé, et les données en mémoire
sont conservées.


{marker examples}{...}
{title:Exemples}

{pstd}Les prix à la consommation : trouver le produit, puis le charger à côté de l'ensemble{p_end}
{phang}{stata `"maplestats find indice des prix à la consommation, lang(fr)"':. maplestats find indice des prix à la consommation, lang(fr)}{p_end}
{phang}{stata `"maplestats table 18-10-0004, members(produits essence) lang(fr)"':. maplestats table 18-10-0004, members(produits essence) lang(fr)}{p_end}
{phang}{cmd:. maplestats table 18-10-0004, geo(Canada) produits("Ensemble" "Essence") names(ipc essence) from(2015m1) lang(fr) clear}{p_end}

{pstd}Le chômage dans toutes les provinces, en panel{p_end}
{phang}{cmd:. maplestats table 14-10-0287, geo(_all) caract(Taux de chômage) type(Désaisonnalisées) from(2015m1) long lang(fr) clear}{p_end}

{pstd}Joindre à ce panel les prix à la consommation de chaque province{p_end}
{phang}{cmd:. maplestats table 18-10-0004, geo(_all) produits(Ensemble) long names(ipc) lang(fr) merge}{p_end}

{pstd}Mettre en dollars de 2020 une variable en dollars, ici {cmd:salaire}{p_end}
{phang}{cmd:. maplestats table 14-10-0064, geo(_all) salaires(Salaire horaire moyen) genre_de(Ensemble) scian(Total) groupe(15 ans) from(2010) long names(salaire) lang(fr) clear}{p_end}
{phang}{cmd:. maplestats deflate salaire, base(2020) by(geographie) lang(fr)}{p_end}

{pstd}La même chose avec des codes : le chômage, puis à côté le taux mensuel moyen du dollar
américain{p_end}
{phang}{cmd:. maplestats vector chomage=v2062815, from(2020m1) lang(fr) clear}{p_end}
{phang}{cmd:. maplestats boc usd=FXUSDCAD, from(2020m1) frequency(monthly) lang(fr) merge}{p_end}
{phang}{cmd:. tsline chomage}{p_end}
{phang}{cmd:. maplestats cite, bibtex saving(sources) lang(fr)}{p_end}

{pstd}Une autre source : trouver son outil et voir ses options{p_end}
{phang}{stata `"maplestats search loyer moyen à Calgary, lang(fr)"':. maplestats search loyer moyen à Calgary, lang(fr)}{p_end}
{phang}{stata `"maplestats describe boc_get_observations"':. maplestats describe boc_get_observations}{p_end}

{pstd}Des taux dans leur propre cadre, gardés dans un dossier pour la prochaine exécution{p_end}
{phang}{cmd:. maplestats boc FXUSDCAD, last(250) frame(rates) cache(data)}{p_end}

{pstd}Un tableau entier de Statistique Canada, limité à deux provinces, à partir de 2024{p_end}
{phang}{cmd:. maplestats download 18-10-0004, geographie("Alberta" "Ontario") produits(Ensemble) from(2024) lang(fr) clear}{p_end}

{pstd}Les lignes d'un tableau de la SCHL, gardées pour la prochaine exécution, et les fichiers d'une
province{p_end}
{phang}{cmd:. maplestats download cmhc_get_table_data, category_level_1(Marché locatif primaire) category_level_2(Taux d'inoccupation (%)) column_field(2) row_field(TIMESERIES) lang(fr) clear}{p_end}
{phang}{stata `"maplestats search Saskatchewan statistics files, lang(fr)"':. maplestats search Saskatchewan statistics files, lang(fr)}{p_end}

{pstd}Les enregistrements de l'Enquête sur la population active : deux mois, et les chômeurs par
province{p_end}
{phang}{cmd:. maplestats pumf lfs, year(2024) month(3 9) keep(lfsstat prov) lang(fr) clear}{p_end}
{phang}{cmd:. tabulate prov lfsstat [iw=finalwt]}{p_end}

{pstd}Un fichier do qui télécharge les mêmes taux auprès de la Banque du Canada{p_end}
{phang}{cmd:. maplestats code boc_get_observations, series_names(FXUSDCAD) recent(12) saving(download_boc.do)}{p_end}


{marker results}{...}
{title:Résultats enregistrés}

{pstd}{cmd:maplestats get}, {cmd:vector} et {cmd:boc} enregistrent les résultats suivants
dans {cmd:r()} :

{synoptset 20 tabbed}{...}
{p2col 5 20 24 2: Scalaires}{p_end}
{synopt:{cmd:r(N)}}nombre d'observations chargées, avant toute fusion{p_end}
{synopt:{cmd:r(k)}}nombre de variables{p_end}
{synopt:{cmd:r(n_citations)}}nombre de citations{p_end}
{synopt:{cmd:r(n_available)}}nombre de lignes que la source a pour l'appel; plus que de lignes chargées quand il en manque{p_end}
{synopt:{cmd:r(n_matched)}}le même nombre, sous son nom de la version 0.5.0{p_end}
{synopt:{cmd:r(n_merged)}}avec {opt merge}, observations qui ont trouvé leur période{p_end}
{synopt:{cmd:r(n_unmatched)}}avec {opt merge}, observations qui ne l'ont pas trouvée{p_end}
{synopt:{cmd:r(n_failed)}}nombre de séries qui n'ont pas pu être lues{p_end}
{synopt:{cmd:r(n_empty)}}nombre de séries sans valeur pour les périodes demandées{p_end}

{p2col 5 20 24 2: Macros}{p_end}
{synopt:{cmd:r(tool)}}l'outil{p_end}
{synopt:{cmd:r(arguments)}}ses arguments, en JSON{p_end}
{synopt:{cmd:r(citation)}}les citations, séparées par des points-virgules (les 100
premières){p_end}
{synopt:{cmd:r(timevar)}}la variable de temps, s'il y en a une{p_end}
{synopt:{cmd:r(panelvar)}}la variable qui nomme les séries, s'il y en a plusieurs{p_end}
{synopt:{cmd:r(dropped)}}les champs laissés de côté sans {opt allvars}{p_end}
{synopt:{cmd:r(cache_file)}}le fichier qu'utilise {opt cache()}{p_end}
{synopt:{cmd:r(limits)}}comment le résultat a été tronqué; vide s'il est entier{p_end}
{synopt:{cmd:r(licence)}}la licence des données, quand la source en indique une{p_end}
{synopt:{cmd:r(left_out)}}les champs du résultat hors des lignes, en JSON{p_end}

{pstd}
{cmd:maplestats pumf} enregistre {cmd:r(N)}, {cmd:r(releases)}, {cmd:r(weight)}, {cmd:r(citation)},
{cmd:r(file)} et {cmd:r(command)}, qui charge de nouveau les mêmes versions. Ses listes enregistrent
{cmd:r(surveys)}.

{pstd}
{cmd:maplestats download} avec un numéro de tableau enregistre {cmd:r(N)}, {cmd:r(k)}, {cmd:r(table)},
{cmd:r(citation)}, {cmd:r(timevar)}, {cmd:r(panelvar)} et {cmd:r(file)}, le fichier lu.

{pstd}
{cmd:maplestats table} y ajoute {cmd:r(table)}, {cmd:r(title)}, {cmd:r(dimensions)},
{cmd:r(vectors)} et {cmd:r(n_missing)}, le nombre de combinaisons de membres pour lesquelles
le tableau n'a pas de série, et {cmd:r(place)}, le membre de la première dimension du tableau,
le plus souvent la géographie, pour la première série. {cmd:maplestats find} enregistre {cmd:r(N)}, {cmd:r(tables)} et
{cmd:r(series)}. {cmd:maplestats deflate} enregistre {cmd:r(varlist)}, {cmd:r(base)},
{cmd:r(geography)} et {cmd:r(timevar)}.

{pstd}
{cmd:maplestats search} enregistre {cmd:r(N)} et {cmd:r(tools)}, et
{cmd:maplestats plan} enregistre {cmd:r(tools)}. {cmd:maplestats describe} enregistre
{cmd:r(tool)}, {cmd:r(options)} et {cmd:r(required)}. {cmd:maplestats code} enregistre
{cmd:r(tool)}, {cmd:r(language)}, {cmd:r(source_url)}, {cmd:r(method)},
{cmd:r(packages)} et {cmd:r(filename)}. {cmd:maplestats raw} enregistre {cmd:r(tool)} et
{cmd:r(filename)}.


{title:Site Web}

{pstd}
{browse "https://maplestats.danielstats.io/fr/stata.html"}


{title:Auteur}

{pstd}
Daniel Sanchez Pazmino{break}
{browse "mailto:dsanchezp998@gmail.com":dsanchezp998@gmail.com}{break}
{browse "https://github.com/dsanchezp18/maplestats-mcp"}

{pstd}
Licence
MIT. Questions et problèmes : {browse "https://github.com/dsanchezp18/maplestats-mcp/issues"}

{pstd}
MapleStats renvoie des données officielles à titre informatif seulement. Il n'est pas
affilié à Statistique Canada ni à aucun autre éditeur.
