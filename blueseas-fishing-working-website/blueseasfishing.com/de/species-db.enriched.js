/* BlueSeas — species DB enrichment (regions/hotspots + basics)

   - Safe merge: fills missing fields for existing species; adds new ones if absent.

   - Fields used by your gallery: name, sci, env, habitat, baits, season, regions, depth?, alias?, img?

*/

(function(){

  const ENRICHED = [

    // ===== Freshwater — Trout/Salmonids =====

    { name:"Regenbogenforelle", slug: "rainbow-trout", sci:"Oncorhynchus mykiss", env:"Freshwater",

      habitat:"Kalte, klare Flüsse und Seen; Stromschnellen, Tailouts, Einlässe.",

      baits:"Inline-Spinner, Blinker, kleine Kurbeln, Würmer, Lachseier, Fliegen (Nymphen, Streamer)",

      season:"Frühling–Herbst; Sommermorgen/-abende; winterliches Unterwasser",

      regions:[

        "Alpenseen der Sierra Nevada (Kalifornien)", "Deschutes + Metolius (OR)", "Madison + Gallatin (MT)",

        "Colorado River Tailwater (Lees Ferry, AZ)", "Zuflüsse der Großen Seen (MI/NY/PA/ON)"

      ]},

    { name:"Bachforelle", slug: "brown-trout", sci:"Salmo trutta", env:"Freshwater",

      habitat:"Kühle Flüsse mit Deckung; unterspülte Ufer; tiefe Becken; Frühlingsbäche.",

      baits:"Minnow-Plugs, Jerkbaits, Spinner, Nightcrawler, Streamer",

      season:"Frühling–Herbst; Nachtangeln im Sommer; winterliches Unterwasser",

      regions:[

        "Driftless source creeks (WI/MN/IA)", "White River (AR-Unterwasser)",

        "Pennsylvania limestone streams", "Neuseeländische Freisteine auf der Südinsel", "Patagonien (AR/CL)"

      ]},

    { name:"Bachsaibling", slug: "brook-trout", sci:"Salvelinus fontinalis", env:"Freshwater",

      habitat:"Kleines kaltes Quellgebiet; Biberteiche; schattierte Stromschnellen.",

      baits:"Kleine Spinner, Trockenfliegen, Würmer, Mikrolöffel",

      season:"Spätfrühling–Frühherbst; Mittag im Hochland",

      regions:[

        "Quellgebiete der Appalachen (NC/VA/WV)", "Teiche in den Adirondack Mountains (NY)",

        "Quellbäche der oberen Großen Seen", "Labrador-Wildnis (Kalifornien)"

      ]},

    { name:"Cutthroat-Forelle", slug: "cutthroat-trout", sci:"Oncorhynchus clarkii", env:"Freshwater",

      habitat:"Westliche Freestones, hohe Seen; langsame Strömungsnähte, Cutbanks.",

      baits:"Trockenfliegen (Hopper), kleine Spinner, Blinker",

      season:"Sommer–Frühherbst (terrestrischer Höhepunkt)",

      regions:[

        "Yellowstone-System (WY/MT)", "Snake River (WY)", "Sierra High Lakes (Kalifornien)", "Flathead-Becken (MT)"

      ]},

    { name:"Steelhead", slug: "steelhead", sci:"Oncorhynchus mykiss (anadrom)", env:"Freshwater",

      habitat:"Unterlauf des Flusses, Ausläufe, Kanäle; Gezeitenzone zu Beginn der Saison.",

      baits:"Perlen, Montagen unter Posen, Spinner, Blinker, Swung-Flies",

      season:"Winterläufe (Dezember–Februar) und Sommerläufe (Juli–Oktober)",

      regions:[

        "Rogue & Umpqua (OR)", "Trinity & Klamath (CA)", "Hoh & Bogachiel (WA)",

        "Zuflüsse der Großen Seen (MI/NY/PA/ON)"

      ]},

    { name:"Königslachs", slug: "chinook-salmon", sci:"Oncorhynchus tshawytscha", env:"Freshwater",

      habitat:"Gezeitenwasser bis zur Flussmitte; tiefe Schlitze bei Tageslicht.",

      baits:"Herings-/Sardellenvorfächer, Spinner, Wobbler, Rogen",

      season:"Herbstläufe; Frühlingsläufe in einigen Systemen",

      regions:["Columbia River (WA/OR)", "Kenai (AK)", "Sacramento-System (Kalifornien)", "Fraser (BC)"]},

    { name:"Silberlachs", slug: "coho-salmon", sci:"Oncorhynchus kisutch", env:"Freshwater",

      habitat:"Langsamere Pools und weiche Kanten an Strukturen.",

      baits:"Spinner, Twitching Jigs, kleine Wobbler, Rogen",

      season:"Herbst (September–November)",

      regions:["Zuflüsse im Puget Sound (WA)", "Bäche im Südosten Alaskas", "Oregons Küstenflüsse", "Zuflüsse der Großen Seen"]},



    // ===== Freshwater — Warm/Coolwater =====

    { name:"Forellenbarsch", slug: "largemouth-bass", sci:"Micropterus salmoides", env:"Freshwater",

      habitat:"Unkraut, Holz, Stege, Bachkanäle; im Frühling flach.",

      baits:"Senko-Würmer, Spinnerbaits, Jigs + Craws, Frösche, Chatterbaits",

      season:"Laichen (Frühling), Oberflächenköder (Morgendämmerung/Abenddämmerung im Sommer), Herbstjagd auf Maifische",

      regions:["Okeechobeesee (FL)","Lake Fork (TX)","Guntersville (AL)","Clear Lake (Kalifornien)","Sam Rayburn (TX)"]},

    { name:"Schwarzbarsch", slug: "smallmouth-bass", sci:"Micropterus dolomieu", env:"Freshwater",

      habitat:"Felsige Flüsse/Seen; Strömungsnähte; Schotterstellen.",

      baits:"Ned-Rigs, Tubes, Jerkbaits, Kurbeln, Topwater Walker",

      season:"Laich im späten Frühjahr; tiefe Buckel im Sommer; Herbstköderläufe",

      regions:["Sankt-Lorenz-Strom (NY/ON)","Untiefen der Großen Seen","Susquehanna (PA)","Door County (WI)"]},

    { name:"Streifenbarsch", slug: "striped-bass", sci:"Morone saxatilis", env:"Freshwater",

      habitat:"Landzungen im Stausee, Flusskanäle; nachts im Licht der Brücken.",

      baits:"Schwimmköder, Bucktails, lebende Maifische, Topwater-Spooks",

      season:"Laichzüge; Nachtbiss im Sommer; im Herbst Jagd auf Schwärme",

      regions:["Sacramento-San Joaquin Delta (Kalifornien)","Lake Texoma (OK/TX)","Hudson River (NY)","Zuflüsse der Chesapeake Bay"]},

    { name:"Glasaugenbarsch", slug: "walleye", sci:"Sander vitreus", env:"Freshwater",

      habitat:"Felsige Landzungen, Bruchkanten, Krautkanten; jagt bei schwachem Licht.",

      baits:"Jig + Minnow, Lebendköder-Rigs, Kurbelköder, Spinnköder",

      season:"Frühlingsflüsse nach dem Laichen; Sommerhöcker; Herbstnachtbiss",

      regions:["Eriesee (OH/PA/ON)","Lake of the Woods (MN/ON)","Columbia River (WA)","Green Bay (WI)"]},

    { name:"Hecht", slug: "northern-pike", sci:"Esox lucius", env:"Freshwater",

      habitat:"Unkrautbeete, Hinterbuchten, Flussmündungen; Hinterhaltplätze.",

      baits:"Spinnerbaits, Spoons, Jerkbaits, große Swimbaits",

      season:"Nach der Eisschmelze flach; Unkraut im Sommer; große Köder im Herbst",

      regions:["Grenzgewässer (MN/ON)","Saskatchewan-Seen","Alaska sloughs","Irische Seen"]},

    { name:"Muskellunge", slug: "muskellunge", sci:"Esox masquinongy", env:"Freshwater",

      habitat:"Landzungen, Unkraut, Fels-/Holzübergänge; folgt dem Köder und beschreibt eine Acht.",

      baits:"Double 10 Bucktails, Jerkbaits, Glidebaits, Gummi",

      season:"Spätfrühling–Herbst; Mondaufgangs-/Sonnenuntergangsfenster",

      regions:["Lake St. Clair (MI/ON)","Green Bay (WI)","St. Lawrence (NY/ON)","Eagle Lake (ON)"]},

    { name: "Blauer Sonnenbarsch", slug: "bluegill", sci:"Lepomis macrochirus", env:"Freshwater",

      habitat:"Unkrautränder, flache Buchten, Stege; Laichflächen im Frühling.",

      baits:"Wurmstücke, kleine Montagen, kleine Kunstköder, Fliegen",

      season:"Frühlingslaich; Sommerschatten; tiefe Becken im Winter",

      regions:["Bundesweite Teiche/Seen (USA)","Krautkanten natürlicher Seen","Landwirtschaftliche Teiche (SE/MW)"]},

    { name:"Schwarzer Crappie", slug: "black-crappie", sci:"Pomoxis nigromaculatus", env:"Freshwater",

      habitat:"Buschhaufen, stehendes Holz, Stege; Schwärme im Mittelwasser.",

      baits:"Kleine Jigs, Minnows, Micro-Crankbaits",

      season:"Vorlaichstadium (Spätwinter), Laichstadium (Frühling), Herbstschwärme",

      regions:["Mississippi-Stauseen","Kentucky","Natürliche Seen in Minnesota","Stauseen mit überschwemmtem Holz in Oklahoma"]},

    { name:"Kanalwels", slug: "channel-catfish", sci:"Ictalurus punctatus", env:"Freshwater",

      habitat:"Tiefe Löcher, Außenbiegungen, Steinschüttungen, warme Zuflüsse.",

      baits:"Fetzenköder, Stinkköder, Hühnerleber, Lebendköder",

      season:"Sommernächte; nach Regenfällen; tiefe Löcher im Winter",

      regions:["Red River (ND/MN)","Santee Cooper (SC)","Trinity River (TX)","Der Missouri River verläuft"]},

    { name:"Gemeiner Karpfen", slug: "common-carp", sci:"Cyprinus carpio", env:"Freshwater",

      habitat:"Flache Schlammflächen, warme Buchten, Flusswirbel.",

      baits:"Mais, Teigbällchen, Brot, Boilies; Fliegen (Karpfenwanzen)",

      season:"Spätfrühling–Herbst (Sichtfischen auf flachen Uferzonen)",

      regions:["Häfen der Großen Seen","Kanäle/Flüsse Großbritanniens und der EU","Nebenarme des Missouri","Städtische Teiche (USA)"]},



    // ===== Saltwater — Inshore/Coastal =====

    { name:"Roter Trommler", slug: "red-drum-redfish", sci:"Sciaenops ocellatus", env:"Saltwater",

      habitat:"Sümpfe, Austernbänke, Uferzonen, Brandungsabschnitte; bewegte Flut.",

      baits:"Goldlöffel, Paddelschwänze + Jigs, Popping Cork + Garnelen, geschnittene Meeräsche",

      season:"Ganzjährig; im Herbst große Fische; im Winter ruhige Lagunen",

      regions:["Louisiana-Sümpfe","Laguna Madre (TX)","Mosquito/Indian River (FL)","Charleston Creeks (SC)"]},

    { name:"Gefleckte Meerforelle", slug: "spotted-seatrout", sci:"Cynoscion nebulosus", env:"Saltwater",

      habitat:"Grasflächen, Löcher, Rinnen, Hafenlichter.",

      baits:"Weiche Kunststoffe, Walk-the-Dog an der Oberfläche, Garnelen unter Posen",

      season:"Frühling–Herbst; tiefe Kanäle im Winter",

      regions:["Tampa Bay (FL)","Laguna Madre (TX)","Louisiana interior bays","Indian River Lagoon (FL)"]},

    { name:"Snook", slug: "snook", sci:"Centropomus undecimalis", env:"Saltwater",

      habitat:"Mangrovenspitzen, Brücken, Durchgänge; Strömungskanten.",

      baits:"Paddelschwänze, Jerk Shads, lebende Nadelfische/Garnelen, Oberflächenköder",

      season:"Sommernächte; Übergänge zwischen Frühling und Herbst",

      regions:["Strände und Buchten im Süden Floridas","Zehntausend Inseln (FL)","Mosquito Lagoon (FL)","Costa Rica Pazifische Ästuare"]},

    { name: "Atlantischer Tarpun", slug: "tarpon", sci:"Megalops atlanticus", env:"Saltwater",

      habitat:"Strände, Buchten, Brücken, Kanäle; wogende Fischschwärme.",

      baits:"Lebende Meeräsche/Krabben, große Schwimmköder, Fliegen",

      season:"Frühjahrs-Sommer-Wanderungen; Jungfische im Herbst in Bächen",

      regions:["Boca Grande (FL)","Islamorada (FL Keys)","Südküste von Puerto Rico","Yucatán (MX)"]},

    { name:"Südliche Flunder", slug: "southern-flounder", sci:"Paralichthys lethostigma", env:"Saltwater",

      habitat:"Kanten von Kanälen, Gräben, Landzungen; Lauerjagd am Grund.",

      baits:"Paddelschwänze + Jigs, Schlammminnows, Garnelen",

      season:"Herbstwanderung zu den Einlässen; Sumpfabflüsse im Frühling",

      regions:["Galveston + Sabine (TX)","Mobile Bay (AL)","Pamlico Sound (NC)","Charleston-Gebiet (SC)"]},

    { name:"Kalifornischer Heilbutt", slug: "california-halibut", sci:"Paralichthys californicus", env:"Saltwater",

      habitat:"Sandige Uferzonen an Strukturen; Häfen; Kanten von Seetang.",

      baits:"Sardinen-/Sardellendrift, Schwimmköder, Bucktails",

      season:"Spätfrühling–Sommer in Küstennähe; im Winter in Häfen",

      regions:["Santa Monica Bay (Kalifornien)","San Diego Bay (Kalifornien)","Monterey Bay (Kalifornien)","Hongkong"]},

    { name:"Gelbschwanz-Bernsteinmakrele", slug: "yellowtail-amberjack", sci:"Seriola lalandi dorsalis", env:"Saltwater",

      habitat:"Kelpränder, vorgelagerte Kelpwälder, felsige Erhebungen.",

      baits:"Lebende Sardine an Fliegenschnur, Oberflächeneisen, Yo-Yo-Jigs",

      season:"Spätfrühling bis Herbst (warmes Wasser drängt vor)",

      regions:["Catalina/San Clemente (CA)","Kelpränder vor Baja Norte","Insel Cedros (Mexiko)","Cortez/43 Fathom Banks (CA)"]},

    { name:"Gebänderter Sandbarsch", slug: "barred-sand-bass", sci:"Paralabrax nebulifer", env:"Saltwater",

      habitat:"Strände, Molen, Buchten, Kelplinien; Gezeiten-/Strömungsränder.",

      baits:"Plastik-Swimbaits an Bleiköpfen, Sardellenstreifen, kleine Eisen",

      season:"Ganzjährig; im Sommer an Sand und Struktur",

      regions:["Santa Monica + PV (CA)","Dana Point bis Oceanside Kelp (CA)","Mission + Molen in der Bucht von San Diego (Kalifornien)"]},

    { name:"Weißer Seebarsch", slug: "white-seabass", sci:"Atractoscion nobilis", env:"Saltwater",

      habitat:"Seetanglinien, Tintenfischbänke, Abbruchkanten; wenig Licht.",

      baits:"Lebende Tintenfische, Swimbaits, Slow-Pitch-Jigs",

      season:"Spätfrühling–Frühsommer (Tintenfischlaich)",

      regions:["Tintenfischgründe vor Catalina (Kalifornien)","Santa Barbara Kanal (Kalifornien)","San Clemente Island (CA)"]},

    { name: "Lengdorsch", slug: "lingcod", sci:"Ophiodon elongatus", env:"Saltwater",

      habitat:"Felshaufen, Felsvorsprünge, Riffe; starke Strukturaffinität.",

      baits:"Jigging-Metall, große Schwimmköder, ganze Köder",

      season:"Saisonzeiten variieren; bester Frühling",

      regions:["Küstennahe Riffe in Oregon/Washington","Monterey/Carmel-Gipfel (Kalifornien)","Außenküste von British Columbia"]},

    { name:"Roter Schnapper", slug: "red-snapper", sci:"Lutjanus campechanus", env:"Saltwater",

      habitat:"Offshore-Riffe, Wracks, Bohrinseln; mittlere Wassertiefe bis Meeresgrund.",

      baits:"Fetzenköder, lebende Nadelfische, vertikale Jigs",

      season:"Reguliert; Sommersaison im Golf",

      regions:["Ölplattformen im Golf von Mexiko (Texas/Louisiana)","Panhandle-Riffe (FL)","künstliche Riffe in Alabama"]},

    { name:"Gag-Zackenbarsch", slug: "gag-grouper", sci:"Mycteroperca microlepis", env:"Saltwater",

      habitat:"Felsvorsprünge, Kalksteingrund, Schiffswracks; lauernde Raubtiere.",

      baits:"Lebende Nadelfische, Schleppwobbler, Jigs",

      season:"Herbst–Winter küstennah (Kaltfronten); küstenfern ganzjährig",

      regions:["Felsvorsprünge vor der Küste der Tampa Bay (FL)","Big Bend Felsen (FL)","Schiffswracks im Golf von Mexiko (FL/AL)"]},

    { name:"Mahi-Mahi (Goldmakrele)", slug: "mahi-mahi-dolphinfish", sci:"Coryphaena hippurus", env:"Saltwater",

      habitat:"Offshore-Unkrautstreifen, Treibgut, Strömungsränder.",

      baits:"Federn, Ballyhoo, Poppers, Jigs",

      season:"Spätfrühling–Herbst (warme Strömungen)",

      regions:["Florida Golfstromrand","Äußere Banken (NC)","Ränder des Puerto-Rico-Grabens","Kelpwälder vor Baja"]}

  ];



  function mergeEnrichment(){

    const db = Array.isArray(window.SPECIES_DB) ? window.SPECIES_DB : (window.SPECIES_DB = []);

    const norm = x => String(x||"").toLowerCase().trim();

    const findMatch = (rec) => db.find(s =>

      norm(s.name||s.species) === norm(rec.name) ||

      norm(s.sci||s.scientific_name) === norm(rec.sci)

    );



    ENRICHED.forEach(rec => {

      const m = findMatch(rec);

      if (m){

        // fill only if missing/empty

        ["env","habitat","baits","season","depth","alias","img"].forEach(k=>{

          if (rec[k] && (!m[k] || (Array.isArray(m[k]) && !m[k].length))) m[k] = rec[k];

        });

        if (rec.regions && (!m.regions || (Array.isArray(m.regions) && !m.regions.length))) m.regions = rec.regions;

      } else {

        db.push({...rec});

      }

    });

  }



  // wait for base DB to exist, then merge

  let tries=0;

  (function wait(){

    if (Array.isArray(window.SPECIES_DB)){ mergeEnrichment(); }

    else if (tries++ < 50){ setTimeout(wait, 100); }

  })();

})();
