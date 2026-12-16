/* BlueSeas — World enrichment pack (multiregion)

   Safe merge: fills missing fields; adds new species if not present.

   Fields: name, sci, env, habitat, baits, season, regions, depth?, alias?, img?

*/

(function(){

  const ENRICHED = [

    // ===== North America — Freshwater (adds or fills) =====

    {name:"Seeforelle", slug: "lake-trout", sci:"Salvelinus namaycush", env:"Freshwater",

     habitat:"Tiefkalte Seen; Hauptseebecken, Buckel, Spitzen.",

     baits:"Jigging Tubes, Schwimmköder, Blinker, toter Köder",

     season:"Eiszeit tief; Frühling flach; Sommerthermokline",

     regions:["Große Seen (MI/ON)", "Flaming Gorge (UT/WY)", "Seen des Ontario-Schildes", "Lake Tahoe (Kalifornien/Nevada)"]},



    {name:"Kokanee-Lachs", slug: "kokanee-salmon", sci:"Oncorhynchus nerka (Binnenland)", env:"Freshwater",

     habitat:"Pelagisch, Schulbildung über tiefen Becken; Sommerthermokline.",

     baits:"Dodger + Hoochie/Mais, kleine Blinker",

     season:"Frühjahr–Sommer",

     regions:["Flaming Gorge (UT/WY)", "Wallowa (OR)", "Stampede (CA)", "Binnenseen von British Columbia"]},



    {name:"Rotlachs", slug: "sockeye-salmon", sci:"Oncorhynchus nerka", env:"Freshwater",

     habitat:"Flüsse + Seen während der Pisten; Seeausgänge.",

     baits:"Fliegen (knochenfischartig spärlich), kleine Blinker",

     season:"Sommerläufe",

     regions:["Bristol Bay (AK)", "Fraser-System (BC)"]},



    {name:"Rosa Lachs", slug: "pink-salmon", sci:"Oncorhynchus gorbuscha", env:"Freshwater",

     habitat:"Gezeiten zu niedrigeren Flüssen; Fahrspuren in Küstennähe.",

     baits:"Kleine Blinker, Spinner, Jigs",

     season:"Sommerläufe in ungeraden Jahren (viele Gebiete)",

     regions:["Puget Sound (WA)", "Südost-Alaska", "Küstenflüsse von British Columbia"]},



    {name:"Ketalachs", slug: "chum-salmon", sci:"Oncorhynchus keta", env:"Freshwater",

     habitat:"Untere Flüsse, Gezeitenabschüttungen.",

     baits:"Jigs, Spinner, auffällige Fliegen",

     season:"Spätherbst",

     regions:["Südost-Alaska", "Puget Sound (WA)", "Flüsse in British Columbia"]},



    {name:"Bullenforelle", slug: "bull-trout", sci:"Salvelinus confluentus", env:"Freshwater",

     habitat:"Kalte, miteinander verbundene Flusssysteme; wandernde Flüsse; tiefe Becken.",

     baits:"Große Streamer, Schwimmköder, Blinker",

     season:"Frühling–Herbst (sofern geöffnet)",

     regions:["Alberta/BC Flüsse", "Idaho/Montana Systeme"]},



    {name:"Arktische Äsche", slug: "arctic-grayling", sci:"Thymallus arcticus", env:"Freshwater",

     habitat:"Kalte klare Flüsse/Seen; Stromschnellen und Gumpen.",

     baits:"Trockenfliegen, kleine Spinner, Mikrolöffel",

     season:"Sommer–Frühherbst",

     regions:["Alaska interior", "NWT/Yukon", "Hochland von Montana"]},



    {name:"Weißer Crappie", slug: "white-crappie", sci:"Pomoxis annularis", env:"Freshwater",

     habitat:"Bürste/stehendes Holz; verschmutzte Reservoirs.",

     baits:"Kleine Montagen, Elritzen, Spinnköder",

     season:"Vorlaichzeit im Spätwinter; Frühlingslaich; Herbstschwärme",

     regions:["Mississippi-Stauseen", "Oklahoma-Seen", "Kentucky-See"]},



    {name:"Gelbbarsch", slug: "yellow-perch", sci:"Perca flavescens", env:"Freshwater",

     habitat:"Krautkanten, mitteltiefe Flachwasserzonen, Schwärme im Becken.",

     baits:"Kleine Montagen, Blinker, Elritzen",

     season:"Ganzjährig; Prime Ice & Frühling/Herbst",

     regions:["Seen im oberen Mittleren Westen", "Simcoe-See (ON)"]},



    {name:"Blauer Wels", slug: "blue-catfish", sci:"Ictalurus furcatus", env:"Freshwater",

     habitat:"Große Flüsse; Kanalvorsprünge; Dämme.",

     baits:"Cut Shad, Echter Bonito, Lebendköder",

     season:"Sommerlicher Nachtbiss; tiefe Winterlöcher",

     regions:["James River (VA)", "Mississippi", "Santee Cooper (SC)"]},



    {name:"Flachkopfwels", slug: "flathead-catfish", sci:"Pylodictis olivaris", env:"Freshwater",

     habitat:"Blockaden, tiefe Löcher, Außenbögen.",

     baits:"Live Bluegill/Shad; große Flussköder",

     season:"Warme Monate (Nacht); Sturz tagsüber in aktuelle",

     regions:["Stauseen/Flüsse in Kansas", "Ohio River", "AZ-Kanäle (eingeführt)"]},



    {name:"Alligatorhecht", slug: "alligator-gar", sci:"Atractosteus spatula", env:"Freshwater",

     habitat:"Altarme, Bayous, langsam fließende Flüsse.",

     baits:"Lebend-/Fetzenköder; Seilköder (verheddern sich in den Zähnen)",

     season:"Warme Monate",

     regions:["Trinity River (TX)", "Küstennahe Bayous in Texas und Louisiana"]},



    {name:"Kettenhecht", slug: "chain-pickerel", sci:"Esox niger", env:"Freshwater",

     habitat:"Unkrautige Buchten, Altarme.",

     baits:"Spinnerbaits, Blinker, Jerkbaits",

     season:"Frühling–Herbst; Winter im Süden",

     regions:["Südost-US-Teiche/-Seen", "Mittelatlantische Gezeitenbäche"]},



    // ===== NA — Inshore/Coastal =====

    {name:"Schwarzer Trommler", slug: "black-drum", sci:"Pogonias cromis", env:"Saltwater",

     habitat:"Austernbänke, Kanäle, Brandungsrinnen; Molen.",

     baits:"Krabben, Garnelen, Fetzenköder; Jigs",

     season:"Ganzjährig; im Frühling Laichzüge großer Trommler",

     regions:["Laguna Madre (TX)", "Louisiana-Sümpfe", "Mosquito Lagoon (FL)", "Äußere Banken (NC)"]},



    {name:"Sträflings-Meerbrasse", slug: "sheepshead", sci:"Archosargus probatocephalus", env:"Saltwater",

     habitat:"Pfeiler, Anlegestellen, Austernbetten.",

     baits:"Geigerkrebse, Garnelen, Seepocken",

     season:"Höhepunkt im Spätwinter und Frühling",

     regions:["FL-Brücken/-einlässe", "Louisiana-Sümpfe", "TX-Mole"]},



    {name:"Schwarzer Seebarsch", slug: "black-sea-bass", sci:"Centropristis striata", env:"Saltwater",

     habitat:"Küstennahe Wracks/Riffe, Felsvorsprünge.",

     baits:"Montagen, Tintenfischstreifen, Muscheln",

     season:"Frühling–Herbst (Tiefe je nach Wassertemperatur)",

     regions:["NJ–MA Riffe", "Chesapeake/Virginia Wracks"]},



    {name:"Tautog (Schwarzfisch)", slug: "tautog-blackfish", sci:"Tautoga onitis", env:"Saltwater",

     habitat:"Steinhaufen, Wracks, Stege.",

     baits:"Grüne Krabben, Asiatische Krabben auf Jigs",

     season:"Frühling und Spätherbst am besten",

     regions:["RI/CT/NY Wracks/Riffe", "NJ-Mole"]},



    {name:"Blaufisch", slug: "bluefish", sci:"Pomatomus saltatrix", env:"Saltwater",

     habitat:"Brandungsströmungen, Einlässe, Blitzangriffe auf Köderfischschwärme.",

     baits:"Metalle, Oberflächenköder, Schwimmköder; Fetzenköder",

     season:"Migrationen im Frühling und Herbst",

     regions:["NY–MA Surf", "NJ Rips", "Äußere Banken (NC)"]},



    {name:"Atlantische Makrele", slug: "atlantic-mackerel", sci:"Scomber scombrus", env:"Saltwater",

     habitat:"Schwärme in Küstennähe und auf hoher See; Ränder von Strukturen.",

     baits:"Sabikis, kleine Metalle, Federn",

     season:"Frühling–Frühsommer",

     regions:["Golf von Maine", "UK/IE-Küsten (auch in EU-Packung)"]},



    {name:"Falscher Weißer Thun (Kleiner Thun)", slug: "false-albacore-little-tunny", sci:"Euthynnus alletteratus", env:"Saltwater",

     habitat:"Blitzangriffe auf Glasfische in Küstennähe; Strömungen.",

     baits:"Epoxy-Jigs, Metallköder, kleine Fliegen",

     season:"Spätsommer–Herbst",

     regions:["Cape Cod–NJ (Herbstlauf)", "Äußere Banken (NC)"]},



    {name: "Kalifornisches Schafskopf", slug: "california-sheephead", sci:"Semicossyphus pulcher", env:"Saltwater",

     habitat:"Kelpwälder, Riffe, Felsformationen.",

     baits:"Krabben/Garnelen, Tintenfisch; Jigs",

     season:"Ganzjährig (bester Sommer/Herbst)",

     regions:["SoCal Seetangleitungen", "Hongkong"]},



    {name:"Seetang (Calico) Bass", slug: "kelp-calico-bass", sci:"Paralabrax clathratus", env:"Saltwater",

     habitat:"Seetangkanten, Kesselfelsen, Häfen.",

     baits:"Schwimmköder, Oberflächeneisen, Kunststoffe",

     season:"Spätfrühling–Herbst",

     regions:["Catalina/Palos Verdes (CA)", "La Jolla Tangwälder (CA)"]},



    {name:"Zinnoberroter Felsenbarsch", slug: "vermilion-rockfish", sci:"Sebastes miniatus", env:"Saltwater",

     habitat:"Tiefe Riffe/Felsvorsprünge; harter Boden.",

     baits:"Montagen, Köderanlagen, langsame Steigung",

     season:"Variiert je nach Region",

     regions:["Monterey/Carmel (Kalifornien)", "Oregon/WA Riffe"]},



    {name:"Cabezon", slug: "cabezon", sci:"Scorpaenichthys marmoratus", env:"Saltwater",

     habitat:"Flache, felsige Riffe, Seetang-Taschen.",

     baits:"Jigs mit Köder, Schwimmköder",

     season:"Saison für Felsenbarsche",

     regions:["Zentral-/Nordkalifornien, Oregon, Washington"]},



    // ===== Offshore — Pelagics (global use) =====

    {name:"Gelbflossenthunfisch", slug: "yellowfin-tuna", sci:"Thunnus albacares", env:"Saltwater",

     habitat:"Blaues Wasser, Temperaturunterbrechungen, Stromkanten.",

     baits:"Schleppfedern, Zedernstöpsel, Druckknöpfe, lebende Köder",

     season:"Warmwassermonate; saisonale Wanderungen",

     regions:["Südkalifornisches/Baja California Offshore-Gebiet", "Florida-Golfstrom", "Kanarische Inseln", "Bänke im Indischen Ozean"]},



    {name:"Blauflossenthunfisch", slug: "bluefin-tuna", sci:"Thunnus thynnus", env:"Saltwater",

     habitat:"Offshore-Köderkonzentrationen; Regalkanten.",

     baits:"Stickbaits, Poppers, Jigs, Lebendköder; Trolled Spread",

     season:"Variiert (Frühling–Herbst in NA/EU)",

     regions:["Cape Cod/Golf von Maine", "Äußere Banken (NC)", "Mittelmeer"]},



    {name:"Wahoo", slug: "wahoo", sci:"Acanthocybium solandri", env:"Saltwater",

     habitat:"Steilabfälle, Hochgeschwindigkeitsbauwerke passieren.",

     baits:"Hochgeschwindigkeits-Trolling, Tieftaucher, Jigs",

     season:"Warme Jahreszeiten; Mondgezeiten",

     regions:["Bahamas/Floridastraße", "Halbinsel Baja California", "Hawaii-Felsvorsprünge"]},



    {name:"Blauer Marlin", slug: "blue-marlin", sci:"Makaira nigricans", env:"Saltwater",

     habitat:"Tiefblaues Wasser in der Nähe von Seebergen; Köderkonzentrationen.",

     baits:"Trollköder, Teaser + Pitchköder",

     season:"Tropische/subtropische warme Jahreszeiten",

     regions:["Azoren", "Madeira", "Golfstrom Bahamas", "Cabo San Lucas (Mexiko)"]},



    {name:"Segelfisch", slug: "sailfish", sci:"Istiophorus platypterus", env:"Saltwater",

     habitat:"Kanten/Weedlines; Köderschulen; Farbveränderungen.",

     baits:"Trolliges Ballyhoo, Baggerteaser, Pechköder",

     season:"Winter FL/Karibik; saisonal anderswo",

     regions:["Palm Beach–Islamorada (FL)", "Guatemala", "Costa Rica Pazifik"]},



    {name:"Schwertfisch", slug: "swordfish", sci:"Xiphias gladius", env:"Saltwater",

     habitat:"Tiefe Tropfenstruktur; tägliche vertikale Migrationen.",

     baits:"Deep-Drop-Kalmar, Boje/Drift-Taktik",

     season:"Nachtsommer; Tag ganzjährig in einigen Bereichen tief fallen",

     regions:["Florida Keys", "Schluchten in Südkalifornien", "Mittelmeer-Schluchten"]},



    // ===== Europe (fresh + salt) =====

    {name:"Atlantischer Lachs", slug: "atlantic-salmon", sci:"Salmo salar", env:"Freshwater",

     habitat:"Stromschnellen, Gumpen, Fließstrecken; klassische Lachsflüsse.",

     baits:"Fliege (Haarflügel, Tuben), Spinner, Blinker",

     season:"Variiert je nach Fluss; Frühling–Herbst",

     regions:["Norwegen Gaula", "Schottland Spey/Dee", "Flüsse Islands", "Russland Kola"]},



    {name:"Zander", slug: "zander", sci:"Sander lucioperca", env:"Freshwater",

     habitat:"Langsame Flüsse und tiefe Seen; Struktur/Kanten.",

     baits:"Jigged Shads, Kurbelköder, lebende Köder",

     season:"Frühling–Herbst; Nacht im Sommer",

     regions:["Becken Ostsee/Elbe/Donau", "UK-Reservoirs (bestückt)"]},



    {name:"Europäischer Barsch", slug: "european-perch", sci:"Perca fluviatilis", env:"Freshwater",

     habitat:"Krautkanten, Molen, Kanäle; dicht beieinander stehende Raubfische.",

     baits:"Kleine weiche Kunststoffe, Spinner, Dropshot",

     season:"Ganzjährig; bester Frühling/Herbst",

     regions:["UK-Kanäle/-Seen", "Skandinavische Seen", "Flüsse in der Mitte der EU"]},



    {name:"Schleie", slug: "tench", sci:"Tinca tinca", env:"Freshwater",

     habitat:"Verkrautete Stillgewässer; Uferbereiche; in den warmen Monaten aktiv.",

     baits:"Würmer, Mais, Brot, Boilies (Method Feeder)",

     season:"Spätfrühling–Sommer",

     regions:["UK/EU Stillgewässer & Kanäle"]},



    {name:"Barbe", slug: "barbel", sci:"Barbus barbus", env:"Freshwater",

     habitat:"Schotterwege, reißende Flüsse; am Grund.",

     baits:"Pellets, Boilies, Fleisch, Käse; Feeder-Rigs",

     season:"Sommer–Herbst",

     regions:["Fluss Wye/Trent/Severn (GB)", "Rhein/Seine/Donau"]},



    {name:"Europäischer Döbel", slug: "european-chub", sci:"Squalius cephalus", env:"Freshwater",

     habitat:"Flüsse mit Ufervegetation; Uferbereiche; Brückenbecken.",

     baits:"Brot, Würmer, kleine Köder, Fliegen",

     season:"Ganzjährig; Sichtangeln in niedrigem, klarem Wasser",

     regions:["UK/EU Flüsse & Kanäle"]},



    {name:"Europäischer Wolfsbarsch", slug: "european-seabass", sci:"Dicentrarchus labrax", env:"Saltwater",

     habitat:"Surfstrände, Flussmündungen, Felsformationen.",

     baits:"Weiche Kunststoffe, Oberflächenstopfen, Metalle, Köder",

     season:"Spätfrühling–Herbst",

     regions:["UK/IE/FR Atlantikküste", "Mittelmeerhäfen"]},



    {name:"Goldbrasse", slug: "gilthead-seabream", sci:"Sparus aurata", env:"Saltwater",

     habitat:"Felsige/sandige Buchten des Mittelmeers; Häfen.",

     baits:"Krabben, Garnelen, Schalentiere; kleine Montagen",

     season:"Warme Monate",

     regions:["Küste Spanien/Italien/Griechenland"]},



    {name:"Atlantischer Kabeljau", slug: "atlantic-cod", sci:"Gadus morhua", env:"Saltwater",

     habitat:"Ufer, Wracks, Riffe; kälteres Wasser.",

     baits:"Jigs, Köder-Rigs (Muscheln/Tintenfische), Pirken",

     season:"Winterfrühling in vielen Bereichen",

     regions:["Norwegens Fjorde", "Island", "Wracks in der britischen Nordsee"]},



    {name:"Pollack", slug: "pollack", sci:"Pollachius pollachius", env:"Saltwater",

     habitat:"Kelpbewachsene Felsformationen, Wracks; Verfolger im Mittelwasser.",

     baits:"Schatten auf Jigheads, Metalle",

     season:"Frühling–Herbst",

     regions:["UK/IE Atlantikküste", "Bretagne"]},



    {name:"Steinbutt", slug: "turbot", sci:"Scophthalmus maximus", env:"Saltwater",

     habitat:"Sandige Ufer in Gezeitennähe; Surfstrände.",

     baits:"Fischstreifen, Sandalen; Schlepplöffel",

     season:"Frühling–Sommer",

     regions:["Nordseebänke", "Biscay beaches"]},



    // ===== Australia / New Zealand / Pacific =====

    {name:"Barramundi", slug: "barramundi", sci:"Lates calcarifer", env:"Brackish",

     habitat:"Mangrovenbäche, Baumstümpfe, Entwässerungsgräben; Stauseen.",

     baits:"Hardbodies, weiche Vibes, Schwimmköder; lebende Meerbarbe",

     season:"Aufbau während der tropischen Regenzeit; Stauseen ganzjährig",

     regions:["NT/QLD Gezeitenbäche (AU)", "Kakadu Billabongs (AU)", "Oberseitige Dämme"]},



    {name:"Murray-Kabeljau", slug: "murray-cod", sci:"Maccullochella peelii", env:"Freshwater",

     habitat:"Große Hindernisse im Fluss, Felsbänke; Hinterhaltangriffe.",

     baits:"Große Schwimmköder, Wakebaits, Spinnerbaits",

     season:"Im Frühling geschlossen (AU); Hauptsaison Sommer/Herbst",

     regions:["Murray-Darling-Becken (AU)"]},



    {name:"Australischer Barsch", slug: "australian-bass", sci:"Macquaria novemaculeata", env:"Freshwater",

     habitat:"Flüsse an der Ostküste; Hindernisse/Stromschnellen; im Winter brackig.",

     baits:"Oberflächendreher, Spinnerköder, Kunststoffe",

     season:"Sommerliche Oberfläche; winterliche Brackwasserschwärme",

     regions:["NSW/QLD Rivers (AU)"]},



    {name:"Dunkler Flachkopf", slug: "dusky-flathead", sci:"Platycephalus fuscus", env:"Saltwater",

     habitat:"Sandbänke in Flussmündungen, Gräben, Abbruchkanten; Lauerjagd.",

     baits:"Weiche Kunststoffe, Vibes, Garnelenköder",

     season:"Frühling–Herbst",

     regions:["NSW/QLD-Mündungen (AU)"]},



    {name:"Schnapper (Australasiatisch)", slug: "snapper-australasian", sci:"Pagrus auratus", env:"Saltwater",

     habitat:"Riffe, Muschelbänke, Kanäle; Köderfischschwärme.",

     baits:"Softbaits, Micro-Jigs, Ledger-Rigs",

     season:"Frühjahrslaich; Herbstaufarbeitungen",

     regions:["Hauraki Gulf (Neuseeland)", "SA/VIC Riffe (AU)"]},



    {name:"Gelbschwanzmakrele", slug: "yellowtail-kingfish", sci:"Seriola lalandi", env:"Saltwater",

     habitat:"Pins, Strömungskanten, Kelpvorsprünge.",

     baits:"Lebendköder, Topwater Stickbaits, Jigs",

     season:"Sommer–Herbst",

     regions:["Bay of Islands (Neuseeland)", "NSW Südküste (AU)"]},



    {name:"Riesentrevally (GT)", slug: "giant-trevally-gt", sci:"Caranx ignobilis", env:"Saltwater",

     habitat:"Riffkanten, Korallenblöcke, Brandungszonen.",

     baits:"Große Poppers, Stickbaits, Jigs",

     season:"Tropische warme Monate",

     regions:["Korallenmeer-Atolle", "Malediven", "Simbabwe Somalia"]},



    {name:"Torpedo-Makrele", slug: "narrow-barred-spanish-mackerel", sci:"Scomberomorus commerson", env:"Saltwater",

     habitat:"Landzungen, Riffpunkte, Köderschulen.",

     baits:"Elritzen, Metallscheiben, lebende Köder",

     season:"Warme Monate",

     regions:["Queensland/Nordaustralien", "PNG/Indonesien"]},



    // ===== Asia =====

    {name:"Mahseer (Golden)", slug: "mahseer-golden", sci:"Tor putitora", env:"Freshwater",

     habitat:"Flüsse im Vorgebirge; schnell fließende Gewässer/Gumpen; Wanderflüsse.",

     baits:"Blinker, Spinner, Pfropfen; Teig/Köder in einigen Regionen",

     season:"Post-Monsun-Tropfen; Winter niedrig klar",

     regions:["Indische Himalaya-Flüsse", "Nepal foothills"]},



    {name:"Schlangenkopf (Riesen-)", slug: "snakehead-giant", sci:"Channa micropeltes", env:"Freshwater",

     habitat:"Mit Wasserpflanzen überwucherte Seen/Kanäle; Lauerjäger.",

     baits:"Frösche, Summerköder, Schwimmköder; lebende Köder",

     season:"Hochwasser in der Regenzeit; Sichtfischen bei Niedrigwasser",

     regions:["Malaysia/Thailand Stauseen", "Borneo-Seen"]},



    {name:"Rohu", slug: "rohu", sci:"Labeo rohita", env:"Freshwater",

     habitat:"Große Flüsse, Teiche, Stauseen.",

     baits:"Teig/Atta, Mais, Brot; Methodenfütterung",

     season:"Warme Monate; abhängig vom Monsun",

     regions:["Gangesbecken (IN/BD)", "Pakistan canals"]},



    {name:"Riesenwels aus dem Mekong", slug: "giant-mekong-catfish", sci:"Pangasianodon gigas", env:"Freshwater",

     habitat:"Große Flussläufe; tiefe Löcher; (mit Fischen besetzte) Stauseen.",

     baits:"Pellet-/Groundbait-Methoden; Lebendköder/Fetzenköder in einigen Gebieten",

     season:"Variiert; oft warme Monate",

     regions:["Mekong-Becken (TH/LA/VN/CN)"]},



    {name:"Siamesischer Karpfen", slug: "siamese-carp", sci:"Catlocarpio siamensis", env:"Freshwater",

     habitat:"Überschwemmungsgebiete, Stauseen (mit Fischbesatz).",

     baits:"Boilies/Pellets/Methodenfütterung; schweres Gerät",

     season:"Warme Monate",

     regions:["Thailändische Stauseen/Fischerei"]},



    // ===== Africa =====

    {name:"Nilbarsch", slug: "nile-perch", sci:"Lates niloticus", env:"Freshwater",

     habitat:"See-/Flussstrukturen, Abbruchkanten; Hinterhalt.",

     baits:"Tiefe Schwimmköder, lebende Köder, Trolling-Plugs",

     season:"Trockene Jahreszeiten; wenig Licht",

     regions:["Viktoriasee (EA)", "Nassersee (EG)"]},



    {name:"Tigerfisch", slug: "tigerfish", sci:"Hydrocynus vittatus", env:"Freshwater",

     habitat:"Schnell fließende Flüsse; Sandbänke/Strömungen; klare Wasserläufe.",

     baits:"Spinner, Blinker, Elritzen; Drahtführer",

     season:"Trockenzeit (niedrigere, klarere Strömungen)",

     regions:["Sambesi, Okavango (BW/NA/ZM)"]},



    {name:"Gelbfisch (Schwarzbarsch)", slug: "yellowfish-smallmouth", sci:"Labeobarbus aeneus", env:"Freshwater",

     habitat:"Stromschnellen/Rinnen; Sichtfischen; Fliegenfischen/Köderfischen.",

     baits:"Nymphen, kleine Kurbeln, weiche Kunststoffe",

     season:"Frühling–Herbst",

     regions:["Vaal (ZA)"]},



    {name:"Galjoen", slug: "galjoen", sci:"Dichistius capensis", env:"Saltwater",

     habitat:"Südafrikanische Brandungsfelsen; Weißwasser.",

     baits:"Redbait/Miesmuscheln; kleine Jigs",

     season:"Winter–Frühling (kühleres Wasser)",

     regions:["Felsstrände Westkap (ZA)"]},



    {name:"Kob (Dunkel/Gefleckt)", slug: "kob-dusky-spotted", sci:"Argyrosomus japonicus", env:"Saltwater",

     habitat:"Brandungslöcher, Flussmündungen, Ästuare.",

     baits:"Lebende Meeräsche, weiche Kunststoffe, Bucktails",

     season:"Herbst–Winter (regional)",

     regions:["Südafrikanische Küste", "Westaustralien (als Mulloway)"]},



    // ===== South America / Caribbean =====

    {name:"Pfauenbarsch", slug: "peacock-bass", sci:"Cichla temensis", env:"Freshwater",

     habitat:"Überflutete Wälder, Lagunen; explosive Bisse an der Oberfläche.",

     baits:"Große Propellerköder, Stickbaits, Jigs",

     season:"Trockenzeit (Niedrigwasser)",

     regions:["Rio Negro (BR)", "Orinoko (VE/CO)"]},



    {name:"Goldener Dorado", slug: "golden-dorado", sci:"Salminus brasiliensis", env:"Freshwater",

     habitat:"Schnelle Läufe, Felsnähte; schwere Struktur.",

     baits:"Streamer, Jerkbaits, Blinker (Drahtführer)",

     season:"Frühling–Herbst (regional)",

     regions:["Ibera-Sumpf (AR)", "Boliviens Dschungelflüsse", "Uruguay-Fluss"]},



    {name:"Pacu", slug: "pacu", sci:"Colossoma/Piaractus spp.", env:"Freshwater",

     habitat:"Langsam fließende Flüsse, überflutete Wälder.",

     baits:"Fruit, nuts, corn, pellets; flies",

     season:"Hohe Wasserstände führen zu Fruchtfall; warme Monate",

     regions:["Amazonasbecken (BR/PE/BO)"]},



    {name: "Riesenantennenwels", slug: "pira-ba-lau-lau", sci:"Brachyplatystoma filamentosum", env:"Freshwater",

     habitat:"Tiefe Amazon-Kanäle; Zusammenflüsse.",

     baits:"Riesige Fetzenköder; schweres Tackle",

     season:"Variiert je nach Fluss; oft fallendes Wasser",

     regions:["Amazon-Hauptstamm (BR)"]},



    {name:"Payara (Vampirfisch)", slug: "payara-vampire-fish", sci:"Hydrolycus scomberoides", env:"Freshwater",

     habitat:"Schnelle felsige Läufe und Stürze; sauerstoffreiches Wasser.",

     baits:"Große Blinker, Montagen, Stickbaits; große Streamer",

     season:"Perioden mit Niedrigwasser",

     regions:["Orinoco-/Amazonas-Stämme (VE/CO/BR)"]},



    {name:"Knochenfisch", slug: "bonefish", sci:"Albula vulpes", env:"Saltwater",

     habitat:"Flache Uferzonen, Seegras, Sand.",

     baits:"Kleine Garnelenfliegen, Jigs",

     season:"Ganzjährige Tropen; Gezeiten- und Sonnenstandschlüssel",

     regions:["Aruba", "Florida Keys", "Yucatán"]},



    {name:"Permit", slug: "permit", sci:"Trachinotus falcatus", env:"Saltwater",

     habitat:"Flache Uferzonen; jagende Fische; vorsichtig.",

     baits:"Krabbenfliegen, kleine Montagen; lebende Krabben",

     season:"Frühling–Herbst (Gezeitenfenster)",

     regions:["Belize", "Yucatán", "Tasten"]},

  ];



  function mergeEnrichment(){

    const db = Array.isArray(window.SPECIES_DB) ? window.SPECIES_DB : (window.SPECIES_DB = []);

    const norm = x => String(x||"").toLowerCase().trim();

    const isEmpty = v => v==null || (typeof v==="String" && !v.trim()) || (Array.isArray(v)&&!v.length);

    const keys = ["env","habitat","baits","season","depth","alias","img","regions"];



    const findMatch = (rec) =>

      db.find(s => norm(s.name||s.species)===norm(rec.name) ||

                   norm(s.sci||s.scientific_name)===norm(rec.sci));



    ENRICHED.forEach(rec=>{

      const m = findMatch(rec);

      if (m){

        keys.forEach(k=>{ if (!isEmpty(m[k]) ) return; if (!isEmpty(rec[k])) m[k]=rec[k]; });

        // also map to alternate property names some DB entries might use

        if (isEmpty(m.scientific_name) && rec.sci) m.scientific_name = rec.sci;

        if (isEmpty(m.species) && rec.name) m.species = rec.name;

      } else {

        db.push({...rec});

      }

    });

  }



  // Wait for base DB, then merge

  let tries=0;

  (function wait(){

    if (Array.isArray(window.SPECIES_DB)){ mergeEnrichment(); }

    else if (tries++ < 60){ setTimeout(wait, 100); }

  })();

})();
