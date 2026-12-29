"""Made-up products in the format of the PSM-API"""
import copy

VERSION = "2026-11-04T07:00:48Z"
NEWER = "2026-12-02T07:00:00Z"
USE = "012345-00/00-001"


def code(code_list, code, text, language="DE"):
    return {"kodeliste": code_list, "kode": code, "sprache": language, "kodetext": text, "sperre": "N"}


TABLES = {
    "stand": [{"datum": VERSION}],
    "mittel": [{"kennr": "012345-00", "mittelname": "Beispiel FLO", "formulierung_art": "SC", "zul_erstmalig_am": "2007-10-18T22:00:00Z",
                "zul_ende": "2027-01-30T23:00:00Z", "mittel_mit_geringem_risiko": None}],
    "mittel_abgelaufen": [{"kennr": "054321-00", "mittelname": "Altes Beispiel", "formulierung_art": "SL", "zul_erstmalig_am": "2003-03-20T23:00:00Z",
                           "zul_ende": "2026-05-30T22:00:00Z", "status": "Zulassungsende durch Zeitablauf", "aufbrauchfrist": "2027-11-29T23:00:00Z"}],
    "wirkstoff": [{"wirknr": "0999", "wirkstoffname": "Examplamid", "genehmigt": "J"}],
    "wirkstoff_gehalt": [{"kennr": "012345-00", "wirknr": "0999", "wirkvar": "X00", "gehalt_rein": 0, "gehalt_rein_grundstruktur": 400, "gehalt_einheit": "GL"}],
    "kode": [
        code(74, "NW1", "Nicht in Gewässer."), code(74, "NT1", "Abdriftmindernde Technik."), code(74, "NW1", "Not into water.", "GB"),
        code(948, "BRSNW", "Winterraps"), code(948, "BRSNS", "Sommerraps"), code(947, "ALOMY", "Acker-Fuchsschwanz"),
        code(25, "LH", "l/ha"), code(4, "LH", "Hydrokultur"), code(25, "GL", "g/l"), code(4, "FX", "Freiland"), code(11, "A", "Ackerbau"),
        code(21, "H", "Herbizid"), code(22, "SC", "Suspensionskonzentrat"), code(27, "SOS", "spritzen oder sprühen"), code(28, "SOS", "falsch"),
        code(28, "AMK", "max. Aufwandmenge für die Kultur bzw. das Kalenderjahr:"), code(29, "T", "Tage"),
        code(30, "FR", "Frühjahr"), code(30, "HE", "Herbst"), code(30, "NA", "nach dem Auflaufen"), code(89, "XF", "abgedeckt"), code(66, "X00", "Grundkörper"), code(66, "X31", "Isopropylammonium-Salz"),
    ],
    "auflagen": [
        {"auflagenr": 1, "ebene": "012345-00", "auflage": "NW1", "anwendbest": "N", "kultur": None, "anwendungstechnik": None,
         "abstand": None, "redu_abstand": None, "weitere_bedingung": None},
        {"auflagenr": 2, "ebene": USE, "auflage": "NT1", "anwendbest": "J", "kultur": None, "anwendungstechnik": None,
         "abstand": 10, "redu_abstand": "50%  5", "weitere_bedingung": None},
    ],
    "awg": [{"awg_id": USE, "kennr": "012345-00", "einsatzgebiet": "A", "anwendungsbereich": "FX", "wirkungsbereich": "H", "anwendungstechnik": "SOS",
             "kultur_erl": None, "schadorg_erl": None, "stadium_kultur_von": "14", "stadium_kultur_bis": None, "stadium_kultur_bem": None,
             "anwendungen_max_je_vegetation": 2, "anwendungen_anz_je_befall": 1, "aw_abstand_von": 10, "aw_abstand_bis": 14,
             "aw_abstand_einheit": "T", "genehmigung": "N", "huk": "N", "anwenderkategorie": "Beruflich"}],
    "awg_kultur": [{"awg_id": USE, "kultur": "BRSNS", "ausgenommen": "J", "sortier_nr": 2},
                   {"awg_id": USE, "kultur": "BRSNW", "ausgenommen": "N", "sortier_nr": 1}],
    "awg_schadorg": [{"awg_id": USE, "schadorg": "ALOMY", "ausgenommen": "N", "sortier_nr": 1}],
    "awg_aufwand": [
        {"awg_id": USE, "aufwandbedingung": " ", "sortier_nr": 1, "m_aufwand": 1.875, "m_aufwand_einheit": "LH", "w_aufwand_von": 200,
         "w_aufwand_bis": 400, "w_aufwand_einheit": "LH"},
        {"awg_id": USE, "aufwandbedingung": "AMK", "sortier_nr": 2, "m_aufwand": 3.75, "m_aufwand_einheit": "LH", "w_aufwand_von": None,
         "w_aufwand_bis": None, "w_aufwand_einheit": None}],
    "awg_wartezeit": [
        {"awg_wartezeit_nr": 7, "awg_id": USE, "kultur": "BRSNW", "anwendungsbereich": "FX", "erlaeuterung": None, "sortier_nr": 1,
         "gesetzt_wartezeit": None, "gesetzt_wartezeit_bem": "XF"},
        {"awg_wartezeit_nr": 8, "awg_id": USE, "kultur": "BRSNS", "anwendungsbereich": "FX", "erlaeuterung": None, "sortier_nr": 2,
         "gesetzt_wartezeit": 35, "gesetzt_wartezeit_bem": None}],
    "awg_wartezeit_ausg_kultur": [{"awg_wartezeit_nr": 8, "kultur": "BRSNW"}],
    "awg_zeitpunkt": [{"awg_id": USE, "zeitpunkt": "HE", "sortier_nr": 3, "operand_zu_vorher": "UND"},
                      {"awg_id": USE, "zeitpunkt": "NA", "sortier_nr": 1, "operand_zu_vorher": None},
                      {"awg_id": USE, "zeitpunkt": "FR", "sortier_nr": 2, "operand_zu_vorher": ","}],
    "awg_verwendungszweck": [{"awg_id": USE, "verwendungszweck": "UNKNOWN"}],
    "awg_bem": [{"awg_id": "other", "auflage_bem": "X"}],
}


def server(version=VERSION, **replaced):
    """Stands in for ``api.fetch``; ``server.requests`` holds the names of the requested tables"""
    data = copy.deepcopy(TABLES) | replaced
    data["stand"] = replaced.get("stand", [{"datum": version}])

    def fetch(table):
        fetch.requests.append(table)
        return data[table]
    fetch.requests = []
    return fetch


def many_restrictions(count):
    return [TABLES["auflagen"][0] | {"auflagenr": number} for number in range(count)]
