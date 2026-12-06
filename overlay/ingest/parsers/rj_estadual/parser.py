"""Replay ALERJ's ordinary-law text section and its explicit situation label."""
import hashlib
import re
from datetime import datetime

from overlay.ingest.parsers.commencement import publication_clause
from overlay.ingest.parsers.state_act_capture import parse_capture, plain
from overlay.ingest.parsers.rj_estadual.tables import legal_text
from overlay.ingest.parsers.rj_estadual.status import evidence, verified
from overlay.ingest.parsers.statutory_articles import start_article


FUNARJ_291 = "adcaeb7e996bae57f51affddd55d3ff4beb58e39104f8700801767a3b737b09f"
TAX_CONTEST_283 = "3a80d9e4d78de77cab53db9387abbd96017c758fa4c9332378361a16b7d8616e"
JUDICIARY_CODE_272 = "694bc02791745f46baf0ccfd1c232af2d70090e58ef7bccc9d613fe0ea56ce57"

PAY_CEILING_374 = "e028b4a4277c1646b36707b24cc92c9fb91d0192fdbb33066895756e025fafa2"
POLICE_STAFFING_312 = "8ebef0976a6e773dd9168b8f1ad01c0e62dd931c7d791639eb75c972c6164c7c"
CIVIL_PROMOTION_423 = "ea3a5a1ef567ac0fc073d4eea03ce53428a6439cba85d12a76048b593b0f6797"
CRAFT_WEEK_403 = "573e1691f86ad68cfe863915d1f2a4ba02bafcbfc8fee89daccd3bc32695279c"
TAX_FEES_383 = "0bb666936f4812db6952d15feaa4fdd90b5f2a69d6a5fa70cae7b8091deaa82e"
ICM_PRODUCTIVITY_415 = "fbb6854b439af7a9a869737102f87f99e50d85dd92a9aa66563a9af0243b13ef"
FIRST_INSTANCE_420 = "4f2d741c621484be3bfda0abdf9bab23c1d2bd6fa36a9bea77888edd1f320fee"
DEVELOPMENT_COUNCIL_421 = "33b7f1c9a4a8638c735264a637d56ef83b93135f0489f73d1f9b26dc062d667c"
PUBLIC_PROSECUTORS_382 = "69aa846b278394bafd6918f1610b4603583769b4e7dc7701b1bec30b831ca1c5"
MILITARY_AGE_LIMITS_467 = "03beaa25851733aaa400cccf74bd4b0a720dd1db969a092845123e500f028b47"
COURT_COSTS_489 = "a6d0bf1896daa12d09a818699510b40e7d1ceff199e79dde4a0c33730a283b6b"
BAND_OFFICERS_457 = "74e0fe648d1d5df1d9f630b41d606b14eeef535b11a6564ed3c865505e9395b9"
ASSEMBLY_PROMULGATION_400 = "053a68e332c72a39124aec82f05d7fc14861a265590f3893c0c4779fabcc55b1"
CENTERED_DATELINES = {
    "3439a429999a8e2743f6d4b4998f0e927d9be5277ef40a205e53a1480162e957":
        "Assembléia Legislativa do estado do Rio de Janeiro, em dezembro de 1983.",
    "dd3f769d6840bc2ea70061251d37314ecefe3126cdbc3b8beba78ec5445995e0": "Rio de Janeiro 04 de dezembro de 1980",
    ASSEMBLY_PROMULGATION_400: "Rio de Janeiro 6 de janeiro de 1981",
    "8fbf7f2badbc4455087a94b48d3dfcfd49e843d9b511d4b601b36081ca01306f": "Rio de Janeiro , 20 de outubro de 1981",
}
VETERANS_DAY_390 = "40bc94dbc3b61082a8574de9f81298a28007436472272eb3e0903c10e9e07ba2"
POLICE_MEDALS_455 = "59936fe41166d86ae9a31e7a021d2077d1319a967fb6d68d7ff2efd400ab758c"
FORENSIC_STAFFING_550 = "cfbb64f96b6dc8d144ced5af608fc3b2c8e2e10d358669fe202964dea3ee9d27"
SPLIT_HEADING_552 = "5aec2997a0805673d3f592353cfbd8016e3e28ed22395ef6bfc0fe9306741a73"
SPLIT_HEADING_553 = "53651a7debb8bebf7f3817a341e76f50050aaedb35033a5c9696124ec8e39bc4"
TAX_APPEALS_547 = "b125b92bf91f4ead58cd410711fb44ca239a7795f380237bd7ccb2eed9739d70"
STAFFING_556 = "675ecde69bfff2c4bc259be8be8f3d56a9a5e519cc33f31209b5c0d6a49eb0ea"
FIRE_BRIGADE_558 = "81417e11c8ebb280aa4fc6b9d530a4882f1e6c8b9e10b4fb219c5f6ef4dd6ddd"
BUDGET_REVISIONS_559 = "03533aaba8b7cf05f8f0d7128966483dc49e8b2c1f59d455729e14dab47f2624"
IPALERJ_BENEFITS_491 = "bb030874fac9adfcecca32d257079e13645cf892858067f1ebb4370814bfb540"
MUNICIPAL_SEATS_541 = "f7545fdeab863832632262c6ef54c347d08117da51c28c48ac63f98fbe59783b"
ADMIN_APPEALS_598 = "6538588683f63d4dd19b7503e0bca84032e79203195bd21e782877c765230acf"
JUDICIARY_REORGANIZATION_606 = "f53f3648959030a0a02a8c5d70d08af9d69d81d20bcfb24c87748aedc6edc095"
DEVELOPMENT_PROGRAM_609 = "c55ee0bb3588fd5fad2fbbb0b5ae2fc9ea6ef8394cf1571a408536541d8b7875"
ACCESSIBILITY_623 = "10f3189ecb55b656d22364a5463b4551ca3f48bf077a1a426eb3bc820e463614"
ASSEMBLY_STAFF_711 = "2f15b39c767f34fac33fa9215aa05eeb208a2c48a33ba2aba98e59c5d8147ed9"
PENSION_REVIEW_708 = "ba6b286b9eb23fcee95cb0d3bd3abe8a4a965c31569e2b57694db69f071479ab"
AMENDMENT_SEQUENCES = {
    PENSION_REVIEW_708: [1, 17, 2, 3, 4, 5, 19, 6],
    # Law 693 quotes an unbolded Article 1 of Law 639 inside its own Article 1.
    "8866b278612448fdde512c2f4be8bd0f67587e932b703902e4b528d34e5e1d8c": [1, 1, 2],
    ACCESSIBILITY_623: [1, 2, 1, 3, 146, 4],
    # Law 615 prints three amended Tax Code labels in regular weight.
    "c333e1b1ed8958590ec961cb76b69d84ce6f5010d0f2943e851adb5c18024501": [1, 83, 87, 99, 2, 3],
    DEVELOPMENT_PROGRAM_609: [1, 6, 1, 2, 2, 3],
    JUDICIARY_REORGANIZATION_606: [1, 2, 17, 18, 31, 32, 33, 34, 3, 4, 5],
    ADMIN_APPEALS_598: [1, 2, 3, 4, 5, 8, 15, 16, 17, 2, 3],
    # Law 585 quotes three articles of the judicial code in regular weight.
    "bb2b6f62e20ea0011b1bea0e80317c49cc8d838dec2141cdcb729e305f064087": [1, 3, 29, 115, 2],
    # Law 570 quotes Article 166 to replace its third paragraph.
    "d876c79347fef28ffdbaadc4c7871d06dd484604a867b12ace39205715c4428a": [1, 166, 2],
    BUDGET_REVISIONS_559: [1, 103, 217, 2, 222, 3, 104, 4, 5],
    FIRE_BRIGADE_558: [1, 1, 2, 2],
    "ff385cb014b3172d058cf4b67452f4b2fb007960a28ce29d10f3c4b120f4d657": [1, 2, 3, 4, 5, 6, 1, 3, 7],
    SPLIT_HEADING_552: [1, 7, 2, 7, 3, 11, 4, 13, 5, 6],
    TAX_APPEALS_547: [1, 255, 256, 260, 263, 265, 266, 267, 268, 271, 2, 3, 4],
    # Law 484 prints the quoted provision in regular weight before the new paragraph.
    "5308c223a447831937d6b375f553ae65a34db2b14bdf69c35056d2c7ad3bed72": [1, 11, 2],
    # Law 385 quotes three regular-weight provisions from two decree-laws.
    "c56e80f4cdd1ec8052b2663f41b831b9de58e64d96c97e068aa9692aa96599fc": [1, 6, 1, 2, 2, 3],
    BAND_OFFICERS_457: [1, 6, 15, 18, 2],
    COURT_COSTS_489: [1, 10, 2],
    MILITARY_AGE_LIMITS_467: [1, 96, 2],
    # Laws 386 and 454 print the quoted provisions in regular weight.
    "dd3f769d6840bc2ea70061251d37314ecefe3126cdbc3b8beba78ec5445995e0": [1, 65, 2],
    "94e72b83515494749a1f4dc3e7294f60f3a81467edca74a34b267849872db50c": [1, 1, 2],
    # Law 436 quotes the amended provision of the judiciary organization code.
    "e6a8082245b4d3d213883c6030c1b294e638e69627de3dbd1d24754d0e0a8f8c": [1, 165, 2],
    # Law 422 quotes the amended provision of the officers' promotion decree-law.
    "76bc4e3e9f9fd6bd633df1a95dfe02decaa73c1265b536f794a4389b94b66d9d": [1, 25, 2],
    FIRST_INSTANCE_420: [
        1, 68, 70, 71, 72, 73, 74, 75, 78, 80, 82, 86, 94, 95, 100, 103, 104,
        108, 109, 111, 112, 113, *range(116, 122), *range(123, 128), *range(130, 138),
        *range(140, 147), 148, 149, 151, *range(2, 16),
    ],
    DEVELOPMENT_COUNCIL_421: [1, 2, 2],
    ICM_PRODUCTIVITY_415: [1, 1, 2, 3],
    TAX_FEES_383: [1, 2, 112, 113, 114, 118, 123, 124, 125, 129, 130, 133, 134, 136, 3],
    # Law 378 quotes article 3 of each of two council decree-laws.
    "b16ecb027ddba8cc38e023a70e35ba12186ec6a3bf786b703f151013b256d211": [1, 3, 2, 3, 3, 4],
    # Law 339 reproduces the former state law’s first article inside its own first article.
    "e1f9ec95ea5add6440ba57e0b9089cbc5d90cff9378d8801a1999fe43c1306f6": [1, 1, 2],
    # Law 323 reproduces two provisions of the military police statute inside article 1.
    "8c3a218fd7d414dba8c5a6db2817bf4ba4d4e8d998f11b753f9c877717c670f0": [1, 91, 92, 2],
    POLICE_STAFFING_312: [1, 9, 2],
    # Law 284 quotes articles 3 and 5 of each of two separate decree-laws.
    "8cb640335c0bdef3617e33dc7645641ada8885f41d79fe0f0a17772197d9b58f": [1, 3, 5, 2, 3, 5, 3, 4],
    # Article 1 of Law 272 reproduces amendments and the new judicial district schedule.
    JUDICIARY_CODE_272: [
        1, *range(10, 24), *range(30, 34), 41, 42, *range(44, 50), 30,
        51, 52, 53, 59, 63, 64, *range(158, 162), *range(163, 173),
        174, 179, 183, 184, 186, 192, 193, 195, 198, 201, 202, 208, 212,
        215, 220, 222, 226, 262, *range(2, 22),
    ],
    # Law 235 reproduces two articles of Decree-Law 13 within its own articles.
    "2abe6e7a15a3826852e8baf99c4307aba15f452ca5fa347b5d6b2fccf0f2ebd4": [1, 1, 2, 2, 3],
    # Law 55/1976 extends the three quoted scholarship provisions.
    "ad74d1dbf8fd89ce5a87108d9d0f0313542c52209a87969970e8b7fa68726754": [1, 1, 2, 3, 2],
    # Law 96/1976 quotes articles 8, 48 and 274 of the amended legislation.
    "1d5bb24ee90f54cff91911d2da3373ca01f95ead30aa90607e0a736566adb9d5": [1, 8, 48, 2, 274, 3],
    # Law 155 quotes the leave provisions; Law 163 quotes the tax provision.
    "ee3a7c963e998787e374024ed821d2c9bf64ae232ad01993d8fa3133264bfe84": [1, 1, 2, 3, 2],
    "257f14a4d4ba4feba3bcb7f98b91c2472086a8181b3a84aef15c01c02ce29755": [1, 76, 2, 3],
    # Law 138/1977 quotes three amended articles before its second article.
    "249bf937f8e68264a201b562191635f27c89fbb22e0f7099092646572abe0d28": [1, 3, 6, 13, 2, 3, 4],
    # Laws 144, 149, 150, 153 and 175 of 1977, respectively.
    "7317348a52ec322713b67a16679bbc3d787dc8fd09f80c1163db9597654f929a": [1, 3, 2, 3, 3],
    "ec7d0b43ceb1679e8ebb35855d4ed9e1b0d9342e708b7d439544d286d6db55bc": [1, 204, 216, 230, 2, 209, 3, 216, 217, 4, 5],
    "c6fc64219ce71b03a07b1bf9d26e474b3ab99c8b2bb73b2d84e8410997f2d8ac": [1, 20, 2],
    "dea5ab3ae484acd7c67375aa2a33dfeaf0ddbe143a0545ffc46c50d0686e8e58": [1, 5, 2, 5, 3, 4],
    "a1cebcc8493c9150a0f9580db2994938bf4c7890356f784a26908ae8a82de65c": [1, *range(5, 37), 2, 3, 4, 6, 5],
}


def noise_law_articles(content):
    """Read the reviewed consolidated edition, including its inserted article 9-A."""
    content = re.sub(r"<s>.*?</s>", "", content, flags=re.I | re.S)
    articles = []
    headings = []
    for fragment in re.split(r"<(?:br|div)\b[^>]*>", content, flags=re.I):
        line = plain(fragment).lstrip("* ").strip()
        if not line:
            continue
        if line.startswith("TÍTULO "):
            headings = [line]
            continue
        if len(headings) == 1:
            headings.append(line)
            continue
        marker = re.match(r"Art\.\s*(\d+)º?(\s*-A)?\s*[-–]", line)
        if marker:
            number = marker[1] + ("-A" if marker[2] else "")
            articles.append(start_article(number, line, [(0, "TÍTULO", " — ".join(headings))]))
        elif articles:
            if line.startswith(("Nova redação dada", "Acrescentado pela", "Incluído pela")):
                articles[-1].setdefault("editorial_notes", []).append(line)
            else:
                articles[-1]["text"] += " " + line
    if [a["number"] for a in articles] != [*map(str, range(1, 10)), "9-A", "10"]:
        raise ValueError("unexpected article sequence in ALERJ Law 126/1977")
    return articles


LAND_DISCRIMINATION_508 = "07a64627746f4bdb3516e1065a01bddae882f3f5cb83dbc897ca3db968527230"
HAZARD_PAY_581 = "6112e16f529921aba9153f1491b2148ce5141222a41ef92feada67c926968c17"
PUBLIC_SERVICE_RETURN_595 = "f897ac99d819638f3897d984126b97dd0dcc879a7cb190239330cc2c207107b6"
DRIVER_PAY_593 = "530fd33fd401351a45c784b6ccb7bbb6031a8923977170ecc4faf42a73b88fcb"
JUSTICE_FINANCE_625 = "5f4add4ca79ec14c8a6a635569d6f559d90421b5a84b1cfe045c313c1f633260"
PROSECUTOR_FINANCE_624 = "3ff98f5ebe22cca3249866e3bd6e2c06ae63f07419830ca006c5fac26ddaeb19"
ABOLITION_OBSERVANCE_697 = "32247ef5610f3854f8b231d91ddeed9e1ccc4e77f24f083f185bf0913354250c"
SCIENCE_PROGRAM_696 = "2938c940705b7c94927eb715058e6211e1a50049c63aec6303169ad882225d47"
MEIER_LODGE_639 = "ab87684ffacdf1f2c7253dee41452e70e66c279cb3e0f68cbdc87cd95226815c"
FIRE_SERVICE_FUND_622 = "ffaa2333755e0ec099d89083129d4b66eacafb3b3236657c779719c13ed311ba"
TAX_STAFF_619 = "88f61dafc4c0ebd878d26515717f2c14d8cfc8ecba3e1845813fbb8ff803d6be"
POLICE_FUND_600 = "1364e8ffc520c12b9cfd54570417ab618431761ce5982f7df93ce4b5d2edd8fd"
TRAFFIC_FINES_591 = "0541b3ac609d080c63c9caf6ee2e72058f01e8ec4d03f5078b6d257edcee8aa0"
FULL_TIME_589 = "eaa0a650c14075c68731a041e0b6330c1fcc7768876c59b7e49f72740b11ab52"
SPECIAL_PENSION_588 = "add29e323dc0d97b2116378f839182e20a5e2e88936f00690d5272229050a2dc"
PENSION_REVIEW_579 = "48da9c5bb2ce7c641906523dea526388c08ad39c87de9e1865030b2f599bc6fa"
MILITARY_STAFFING_544 = "ff9d94cc6384d9089f95b091786b8048e5386e48f4cd21b2be5360d62506df98"
GAZETTE_CORRECTION = re.compile(r"\* (Retificação(?: com acréscimo)? feita no D\.O\. - P\.I, de \d{2}/\d{2}/\d{4}\.)")


def extract(body):
    html = body.decode("cp1252")
    if "<title>Lei Ordinária</title>" not in html:
        raise ValueError("unsupported ALERJ document type")
    sections = re.split(r'<a\s+name="_Section[12]"\s*>', html, flags=re.I)
    if len(sections) != 3:
        raise ValueError("missing ALERJ text section boundary")
    header, section, _ = sections
    digest = hashlib.sha256(body).hexdigest()
    if digest == MILITARY_STAFFING_544:
        # Retain the publisher’s replacement paragraphs and their attributions.
        section = re.sub(r"<s>.*?</s>", "", section, flags=re.I | re.S)
    if digest == LAND_DISCRIMINATION_508:
        # The supplier preserves original words as struck text alongside the corrigenda.
        section = re.sub(r"<s>.*?</s>", "", section, flags=re.I | re.S)
        section = re.sub(
            r'(<font color="#0000FF" face="Arial">[^<*]+?)\s*\*(\s*</font>)',
            r"\1\2", section,
        )
    if hashlib.sha256(body).hexdigest() == PUBLIC_PROSECUTORS_382:
        section = re.sub(r"<s>.*?</s>", "", section, flags=re.I | re.S)
        section = re.sub(r'(<b><font color="#0000FF" face="Arial">)\* *(?=Art\. (?:9º|30)<)',
                         r"\1", section)
        section = section.replace('<b><font color="#0000FF" face="Arial">*</font></b>', "", 1)

    # This archived edition explicitly strikes the superseded first article
    # and identifies its replacement and amending law with an asterisk.
    if hashlib.sha256(body).hexdigest() == "f097ab1225382794aa27316d5f369f3d4934fab890088f5360e194594de4b582":
        section = re.sub(r"<s>.*?</s>", "", section, flags=re.I | re.S)
        section = re.sub(r'<b><font[^>]*>\*</font></b>(?=<b><font)', "", section, flags=re.I)

    # In Law 238 the publisher marks the fifth article and strikes only §§ 1–4.
    if hashlib.sha256(body).hexdigest() == "cd81f1234992f8dd5bf608a535185fe7437b990831208979b6d4fb890ce412c0":
        section = re.sub(r"<s>.*?</s>", "", section, flags=re.I | re.S)
        section = re.sub(r'<font color="#0000FF" face="Arial">\*\s*</font>', "", section)

    if hashlib.sha256(body).hexdigest() == FUNARJ_291:
        section = re.sub(r"<s>.*?</s>", "", section, flags=re.I | re.S)
        # The publisher bolds the entire replacement caput, including its label.
        section = section.replace('*Art. 1º - ', 'Art. 1º -</font></b> <font face="Arial">', 1)
        section = section.replace("museu.</font></b>", "museu.</font>", 1)
        section = section.replace("*a) -", "a) -")
    if hashlib.sha256(body).hexdigest() == TAX_CONTEST_283:
        section = section.replace('<b><font color="#0000FF" face="Arial">*</font></b>', "")
        section = section.replace("*Parágrafo único", "Parágrafo único")

    identity = re.search(r"Lei nº\s*(\d+)\s*/\s*(\d{4})", plain(header), re.I)
    act_date = re.search(r"Data da Lei\s*(\d{2}/\d{2}/\d{4})", plain(header), re.I)
    if not identity or not act_date:
        raise ValueError("missing ALERJ document identity")
    date = datetime.strptime(act_date[1], "%m/%d/%Y").date()
    if date.year != int(identity[2]):
        raise ValueError("conflicting ALERJ identity years")
    if digest in {SPLIT_HEADING_552, SPLIT_HEADING_553}:
        # The publisher splits the law label, number and date across font runs.
        section = re.sub(
            r'<b><font face="Arial">LEI N</font></b><font face="Arial">º</font>'
            r'<b><font face="Arial"> </font></b><b><font face="Arial \(W1\)">(\d+, )</font></b>'
            r'<b><font face="Arial">(DE [^<]+)</font></b>',
            r'<b>LEI Nº \1\2</b>', section, count=1,
        )
    # Some publisher headings put the year in a second bold font run.
    section = re.sub(
        r'(<b><font face="Arial">LEI N[º°] [^<]+ DE )</font></b>'
        rf'<b><font face="Arial">({re.escape(identity[2])}\.)</font></b>',
        r"\1\2</font></b>", section, count=1,
    )
    heading = next((tag for tag in re.finditer(r"<b>(.*?)</b>", section, re.I | re.S)
                    if re.match(r"^LEI\s+N\s*[º°]", plain(tag[1]), re.I)), None)
    title = plain(heading[1]) if heading else ""
    heading_number = re.search(r"\d[\d.]*", title)
    if not heading_number or int(identity[1]) != int(heading_number[0].replace(".", "")):
        raise ValueError("ALERJ text heading and catalog number disagree")

    situation = re.search(r"Texto da Lei\s*\[\s*([^\]]+?)\s*\]", plain(section), re.I)
    publisher_status = situation[1].strip() if situation else None
    # The dateline precedes the governor's signature after the last provision.
    dateline = (r'(?:(?:<div\b[^>]*>|<b>|<font\b[^>]*>)\s*)+'
                r'(?:Rio\s+de\s+Janeiro,\s*(?:(?:em|de)\s+)?\d|Assembl[eé]ia\s+Legi{1,2}slativa do Estado do Rio de Janeiro,?\s+(?:em\s+)?\d)')
    if hashlib.sha256(body).hexdigest() == "8ff1c6c0a5edfa4326f4b8423a70a40d2173b8a3134a4b348a8187654c8468aa":
        # This edition omits the second r in the closing dateline.
        dateline = dateline.replace("Janeiro", "Janeio", 1)
    centered_dateline = CENTERED_DATELINES.get(hashlib.sha256(body).hexdigest())
    if centered_dateline:
        # These editions omit the comma or print a space before it.
        dateline = r'<div align="center">\s*<b>\s*<font[^>]*>' + re.escape(centered_dateline)
    article_section = re.split(dateline, section, maxsplit=1, flags=re.I)
    if len(article_section) == 1:
        # Some editions print the centered governor signature without a dateline.
        signature = (r'<div align="center">\s*<b>\s*<font[^>]*>'
                     r'A\. DE P\. CHAGAS FREITAS - Governador</font></b>')
        article_section = re.split(signature, section, flags=re.I)
    if len(article_section) != 2:
        raise ValueError("unrecognized ALERJ signature boundary")
    if hashlib.sha256(body).hexdigest() in INCOMPLETE_EDITION_REASONS:
        return title, identity[1], date.isoformat(), [], publisher_status, ""
    if ((identity[1], identity[2]) in {("176", "1977"), ("277", "1979"), ("375", "1980")}
            and re.search(r"discriminação dos anexos.*?desdobramento sintético", plain(article_section[0]), re.I)
            and not re.search(r"\bANEXO\s+(?:I|1)\b", plain(article_section[1]), re.I)):
        if hashlib.sha256(body).hexdigest() in INCOMPLETE_BUDGET_CAPTURES:
            return title, identity[1], date.isoformat(), [], publisher_status, ""
        raise ValueError("ALERJ budget summary refers to detailed annexes absent from the captured publication")
    if hashlib.sha256(body).hexdigest() == "5129ca631f444998ec94ab1799f32d50826de1693823e8ac434389ef0b584739":
        articles = noise_law_articles(article_section[0])
        current_section = re.sub(r"<s>.*?</s>", "", section, flags=re.I | re.S)
        return title, identity[1], date.isoformat(), articles, publisher_status, legal_text(
            re.split(r"</b>", current_section, maxsplit=1, flags=re.I)[-1])
    if hashlib.sha256(body).hexdigest() == VETERANS_DAY_390:
        current = re.sub(r"<s>.*?</s>", "", section, flags=re.I | re.S)
        operative = legal_text(re.sub(r"<s>.*?</s>", "", article_section[0], flags=re.I | re.S))
        provisions = re.search(
            r"(Art\. 1º .+?)\s*\((Redação dada pela Lei 10398/2024)\) "
            r"(Art\. 2º - .+?) \*(Art\. 2ª-A\. .+?) \* "
            r"\((Art\. 2ª-A incluído pela Lei 10398/2024)\) (Art\. 3º - .+)$",
            operative,
        )
        if not provisions:
            raise ValueError("unexpected consolidated provisions in ALERJ Law 390")
        first, first_note, second, inserted, inserted_note, final = provisions.groups()
        articles = [start_article(number, wording, []) for number, wording in (
            ("1", first), ("2", second), ("2-A", inserted), ("3", final),
        )]
        articles[0]["editorial_notes"] = [first_note]
        articles[2]["editorial_notes"] = [inserted_note]
        return title, identity[1], date.isoformat(), articles, publisher_status, legal_text(
            re.split(r"</b>", current, maxsplit=1, flags=re.I)[-1])
    content = article_section[0]
    # Some originals print the ordinal in the same regular-weight font as its text.
    # In these editions bold marks the amending law's own articles.
    # Verify the independent visible sequence including every quoted article.
    if digest == PAY_CEILING_374:
        # The publisher places a standalone footnote marker before article 5.
        content = content.replace('<b><font color="#0000FF" face="Arial">*</font></b><b><s>', '<b><s>', 1)
    if digest in {
        "e0363e3b367ed6b3cb280c0063c3f9ade8aa8ae991c4081dfbf40522b834e70b",
        "417ce0f970c02b071af7528d9b4c95a6a50c76ff2d9b6326519c1e462293842f",
        "a499a944df2fd021b8fb12362262c3056899d0a042b162e7e705f6a711c6df7e",
        "e6134cb3fb407fdac83a7c46eed7cbe0240cd3e856e2a80392ee4dd274a2bc56",
    }:
        # The publisher prints a stray hyphen before the first article number.
        content = content.replace("Art. -1", "Art. 1", 1)
    if digest == CRAFT_WEEK_403:
        # Asterisks identify the replacement; strikethrough marks the former edition.
        content = re.sub(r"<s>.*?</s>", "", content, flags=re.I | re.S)
        content = re.sub(r'(face="Arial">)\* *(Art\. \dº </font></b>)', r"\1\2", content)
        content = content.split("* Ementa - Nova redação", 1)[0]
    if digest == CIVIL_PROMOTION_423:
        content = content.replace('<b><font color="#0000FF" face="Arial">* </font></b><b><s>', '<b><s>', 1)
    if digest == FORENSIC_STAFFING_550:
        content = content.replace(
            '<b><font color="#0000FF" face="Arial">Art. 1º - Fica incluída',
            '<b>Art. 1º -</b><b><font color="#0000FF" face="Arial"> Fica incluída',
            1,
        )
    if digest == BUDGET_REVISIONS_559:
        content = content.replace(
            '<b><font color="#0000FF" face="Arial">* </font></b><b><s><font face="Arial">Art. 4º',
            '<b><s><font face="Arial">Art. 4º', 1,
        )
    if digest == MUNICIPAL_SEATS_541:
        content = content.replace(
            '<font color="#800080" face="Arial">* Art. 2º - ',
            '<b>Art. 2º -</b><font color="#800080" face="Arial"> ', 1,
        )
    if digest == IPALERJ_BENEFITS_491:
        content = re.sub(r"<s>.*?</s>", "", content, flags=re.I | re.S)
        content = content.replace(
            '<b><font color="#0000FF" face="Arial">*</font></b><b><font face="Arial"> </font></b><b>',
            '<b>', 1,
        )
    if digest == SPECIAL_PENSION_588:
        content = content.replace(
            '<b><font color="#000080" face="Arial">* </font></b><b><s><font face="Arial">Art. 3º',
            '<b><s><font face="Arial">Art. 3º', 1,
        )
    if digest == FIRE_SERVICE_FUND_622:
        content = re.sub(r"<s>.*?</s>", "", content, flags=re.I | re.S)
        content = content.replace(
            '<font color="#0000FF" face="Arial">* A</font><font color="#0000FF" face="Arial">rt. 1º </font>',
            "<b>Art. 1º</b> ", 1,
        ).replace(
            '<b><font face="Arial">Art. 2º</font></b><font face="Arial"> - Constituem receitas',
            "<br><b>Art. 2º</b> - Constituem receitas", 1,
        ).replace(
            '<font color="#0000FF" face="Arial">Art. 6º O saldo positivo',
            '<b>Art. 6º</b><font color="#0000FF" face="Arial"> O saldo positivo', 1,
        )
    if digest == TAX_STAFF_619:
        content = content.replace(
            'face="Arial">* Art. 1º -', 'face="Arial">Art. 1º -', 1,
        )
    if digest == ASSEMBLY_STAFF_711:
        content = content.replace('face="Arial">*Art. 1º -', 'face="Arial">Art. 1º -', 1)
    if digest == POLICE_FUND_600:
        content = re.sub(r"<s>.*?</s>", "", content, flags=re.I | re.S)
        content = content.replace(
            '<font color="#0000FF" face="Arial">Art. 1º Fica instituído',
            '<b>Art. 1º</b><font color="#0000FF" face="Arial"> Fica instituído', 1,
        ).replace('<b><font face="Arial">Art. 3</font></b><font face="Arial">º -',
                  '<b><font face="Arial">Art. 3º</font></b><font face="Arial"> -', 1)
    if digest == PAYROLL_LEVELING_680:
        # The leading asterisk labels the editorial note, not the article.
        content = content.replace(
            '<b><font color="#FF0000" face="Arial">*</font></b><b><font face="Arial">Art. 6º -',
            '<b><font face="Arial">Art. 6º -', 1,
        )
    if digest == PENSION_REVIEW_708:
        # Use the publisher's repeal marker as the boundary for the former article.
        content = re.sub(r"<s>.*?</s>", "", content, flags=re.I | re.S)
        content = re.sub(r'<b><font color="#0000FF" face="Arial">\*\s*</font></b>', "", content)
        content = content.replace(
            '<b><font color="#0000FF" face="Arial">* Art. 4º - Artigo',
            '<b>Art. 4º -</b><b><font color="#0000FF" face="Arial"> Artigo', 1,
        )
        content = re.sub(r'<b><font color="#FF0000" face="Arial">V\s*</font></b>', "", content)
    reviewed_sequence = AMENDMENT_SEQUENCES.get(digest)
    if not reviewed_sequence:
        content = re.sub(r'(<br\b[^>]*>\s*<font\b[^>]*>)(Art\.\s*\d+[º°])(?=\s*[-–—])',
                         r'\1<b>\2</b>', content, flags=re.I)
    markers = []
    for match in re.finditer(r"<b>(.*?)</b>", content, re.I | re.S):
        label = plain(match[1])
        if digest == MILITARY_AGE_LIMITS_467 and re.fullmatch(r"Art\. 96 - \.+", label):
            # The bold dot leader marks a provision quoted inside article 1.
            continue
        # Lei 73/1976 prints its second ordinal as “At 2.º”.
        misprint = re.fullmatch(r"At (\d+)\.º", label)
        if misprint:
            markers.append((match, misprint[1]))
            continue
        if not re.match(r"^Art\.\s*\d", label, re.I):
            continue
        article = re.fullmatch(r"Art\.\s*([\d.]+(?:-[A-Z]+)?)(?:[º°ª]\.?)?\s*[-–—]?", label, re.I)
        if not article:
            raise ValueError(f"unrecognized ALERJ article label: {label}")
        markers.append((match, article[1].replace(".", "")))
    # Compare independently against visible line starts. Reject unsupported hierarchy.
    paragraph_tags = "br|div"
    if digest in {
        LAND_DISCRIMINATION_508, MILITARY_STAFFING_544, PENSION_REVIEW_579,
        HAZARD_PAY_581, SPECIAL_PENSION_588, FULL_TIME_589, TRAFFIC_FINES_591, DRIVER_PAY_593,
        PUBLIC_SERVICE_RETURN_595, ADMIN_APPEALS_598, POLICE_FUND_600,
        ACCESSIBILITY_623, PROSECUTOR_FINANCE_624, JUSTICE_FINANCE_625, SCIENCE_PROGRAM_696,
    }:
        paragraph_tags += "|p"
    parts = re.split(rf"(</ul\s*>|<(?:{paragraph_tags})\b[^>]*>)", content, flags=re.I)
    lines = []
    visible = []
    quoted_offsets = set()
    previous_line = ""
    replacement_articles = []
    offset = 0
    for part, divider in zip(parts[::2], [*parts[1::2], ""], strict=True):
        start = offset
        offset += len(part) + len(divider)
        line = plain(part)
        lines.append(line)
        if not line:
            continue
        lead = re.match(r"^Art\.\s*(\d+)", line, re.I) or re.match(r"^At (\d+)\.º\s*[-–—]", line)
        if reviewed_sequence:
            lead = re.match(r'^[“"]?Art\.\s*(\d+)', line, re.I)
            if lead:
                visible.append(int(lead[1]))
            continue
        if lead:
            # A preceding amendment names the nested provision in another act.
            target = re.search(
                r"\bart(?:\.|igo)\s*(\d+)(?: e seu parágrafo único)?\s+d[ao] (?:Decreto-lei|Lei)\b"
                r".*(?:passa (?:a )?vigor(?:ar)? com a seguinte redação|passa a ter a seguinte redação|"
                r"fica acrescido do seguinte inciso|parágrafo único com a seguinte redação):\s*$",
                previous_line, re.I,
            )
            paired = re.search(r"\bart\.\s*(\d+) e (\d+) do Decreto-lei\b.*passam a ter a seguinte redação:\s*$",
                               previous_line, re.I)
            if paired:
                replacement_articles = list(paired.groups())
            if replacement_articles:
                if lead[1] != replacement_articles.pop(0):
                    raise ValueError("unexpected article in quoted ALERJ amendment")
            elif not target or lead[1] != target[1]:
                visible.append(int(lead[1]))
                previous_line = line
                continue
            for match, number in markers:
                if not (start <= match.start() < start + len(part) and number == lead[1]):
                    continue
                if number == str(len(visible) + 1) and not any(
                    later.start() >= start + len(part) and later_number == number
                    for later, later_number in markers
                ):
                    raise ValueError("ambiguous ALERJ article boundaries")
                quoted_offsets.add(match.start())
        previous_line = line
    if digest == "ee3a7c963e998787e374024ed821d2c9bf64ae232ad01993d8fa3133264bfe84":
        # The publisher also bolds the placeholder and last article inside the quotation.
        if [n for _, n in markers] != ["1", "2", "3", "2"]:
            raise ValueError("unexpected quoted articles in ALERJ Law 155")
        markers = [markers[0], markers[-1]]
    if digest == "4765077837d48103bb86869a28ffa956dd91e7583809d764f05f656e58d8d1aa":
        # Law 372 bolds both quoted Tax Code provisions as well as its own articles.
        if [number for _, number in markers] != ["1", "192", "2", "257", "3"]:
            raise ValueError("unexpected quoted articles in ALERJ Law 372")
        markers = markers[::2]
    if digest == POLICE_STAFFING_312:
        # The publisher bolds the quoted article above the medical staffing table.
        if [number for _, number in markers] != ["1", "9", "2"]:
            raise ValueError("unexpected quoted article in ALERJ Law 312")
        markers = [markers[0], markers[-1]]
    if digest == JUDICIARY_CODE_272:
        # Both the enacted and quoted provisions are bold. The unique printed
        # feminine ordinal resumes the outer act after its district schedule.
        second, = (i for i, (match, _) in enumerate(markers) if plain(match[1]) == "Art. 2ª")
        markers = [markers[0], *markers[second:]]
    if digest == ICM_PRODUCTIVITY_415:
        # The quoted article 1 introduces the four inserted paragraphs.
        if [int(number) for _, number in markers] != reviewed_sequence:
            raise ValueError("unexpected quoted articles in ALERJ Law 415")
        del markers[1]
    if digest == FIRST_INSTANCE_420:
        # These editions bold the quoted provisions inside article 1.
        if [int(number) for _, number in markers] != reviewed_sequence:
            raise ValueError("unexpected quoted ALERJ provisions")
        markers = [markers[0], *markers[-14:]]
    if digest in {BAND_OFFICERS_457, COURT_COSTS_489}:
        # ALERJ bolds the provisions quoted inside article 1.
        if [int(number) for _, number in markers] != reviewed_sequence:
            raise ValueError("unexpected quoted ALERJ articles inside article 1")
        markers = [markers[0], markers[-1]]
    if digest == DEVELOPMENT_PROGRAM_609:
        # Article 1 bolds the three amended decree-law article labels.
        if [int(number) for _, number in markers] != reviewed_sequence:
            raise ValueError("unexpected quoted development programme articles")
        markers = [markers[0], *markers[-2:]]
    if digest == TAX_APPEALS_547:
        # The first article quotes nine amended Tax Code articles in bold.
        if [int(number) for _, number in markers] != reviewed_sequence:
            raise ValueError("unexpected quoted articles in ALERJ Law 547")
        markers = [markers[0], *markers[-3:]]
    if digest == JUDICIARY_REORGANIZATION_606:
        # Article 2 also bolds the six amended judiciary code article labels.
        if [int(number) for _, number in markers] != reviewed_sequence:
            raise ValueError("unexpected quoted judiciary code articles")
        markers = [*markers[:2], *markers[-3:]]
    if digest == TAX_FEES_383:
        # Article 2 quotes twelve Tax Code provisions in bold.
        if [int(number) for _, number in markers] != reviewed_sequence:
            raise ValueError("unexpected quoted articles in ALERJ Law 383")
        markers = [*markers[:2], markers[-1]]
    markers = [(match, number) for match, number in markers if match.start() not in quoted_offsets]
    expected = list(range(1, len(markers) + 1))
    if replacement_articles:
        raise ValueError("incomplete quoted ALERJ amendment")
    visible_expected = reviewed_sequence or expected
    if visible != visible_expected or [n for _, n in markers] != [str(n) for n in expected]:
        raise ValueError("ambiguous ALERJ article boundaries")
    single = [m for m in re.finditer(r"<b>(.*?)</b>", content, re.I | re.S)
              if re.fullmatch(r"Artigo único\s*[-–—]?", plain(m[1]), re.I)]
    if single:
        if markers or len(single) != 1 or sum(bool(re.match(r"^Artigo único\b", line, re.I)) for line in lines) != 1:
            raise ValueError("ambiguous ALERJ single article")
        markers = [(single[0], "único")]
    articles = []
    chapter_spacing = "br|p" if digest == LAND_DISCRIMINATION_508 else "br"
    for i, (match, number) in enumerate(markers):
        if not number:
            raise ValueError("unrecognized ALERJ article label")
        end = markers[i + 1][0].start() if i + 1 < len(markers) else len(content)
        previous = plain(content[:match.start()])
        # Laws 141 and 322 leave an opening quotation mark in a proper name.
        reviewed_name = (
            number == "2" and digest in {
                "6a72d3c8e4c084b5807a4081a02c7a6458360eb28b4f103dc1bc35304d852434",
                "4eed7dfd2bc32b9daf3f5f14132f06ce8ef9efcf93b3e616db5ec102c4542166",
            }
        ) or digest in {CIVIL_PROMOTION_423, "995274d1a4953b697d8a4c492ac5a072ad54ae190fb876e3cddd2b1a0674b495"}
        # Law 452 mixes straight opening and curled closing quotation marks.
        reviewed_name = reviewed_name or (number in {"3", "4", "5"} and digest ==
            "a5398aede225ff471ccb85cef4217d9b2f8829a22ee9cbaa9e813ad02de6abea")
        # Law 382 prints an unmatched closing quote after "Anexo I" in article 9.
        reviewed_name = reviewed_name or (digest == PUBLIC_PROSECUTORS_382 and int(number) >= 10)
        # Law 293 has an unmatched quote in its title and two closing quotes in article 1.
        if not (reviewed_sequence or reviewed_name) and (previous.count("“") != previous.count("”") or previous.count('"') % 2):
            raise ValueError("quoted ALERJ article boundary requires review")
        fragment = content[match.start():end]
        chapter = re.search(rf'<div\b[^>]*>\s*(?:<(?:{chapter_spacing})\b[^>]*>\s*)*<b>\s*(?:<font\b[^>]*>)?\s*(?:CAPÍTULO|TÍTULO|SEÇÃO|LIVRO)\b',
                            fragment, re.I)
        if chapter and not reviewed_sequence:
            fragment = fragment[:chapter.start()]
        text = legal_text(fragment)
        article = start_article(number, text, [])
        if digest == LAND_DISCRIMINATION_508:
            notes = GAZETTE_CORRECTION.findall(text)
            if notes:
                article.update(text=" ".join(GAZETTE_CORRECTION.sub("", text).split()),
                               editorial_notes=notes)
        articles.append(article)
    if digest == "9e05333d28f034c7e153a22ffb48e7b10c51701929dacb259ff5fbe02e6e86d5":
        for article in articles[:2]:
            wording, separator, note = article["text"].rpartition(" * ")
            if not separator or note != "ver: Lei nº 790/1984." or wording.count("*") != 1:
                raise ValueError("missing deadline cross-reference in ALERJ Law 690")
            article.update(text=wording.replace("*", "", 1), editorial_notes=[note])
    if digest == PENSION_REVIEW_708:
        fourth = articles[3]
        note = "Artigo e Parágrafo Único revogados pelo art. 21 da Lei 1685/90"
        if fourth["text"] != f"Art. 4º - {note}":
            raise ValueError("missing repeal attribution in ALERJ Law 708")
        fourth.update(text="Art. 4º - (Revogado)", editorial_notes=[note])
    if digest == PAYROLL_LEVELING_680:
        sixth = articles[5]
        wording, marker, note = sixth["text"].partition(" *Lei 711/83")
        if not marker:
            raise ValueError("missing source note in ALERJ Law 680")
        sixth.update(text=wording, editorial_notes=[marker.strip() + note])
    if digest == POLICE_MEDALS_455:
        # ALERJ prints both additions and their attributions outside bold article markers.
        third = articles[2]
        pattern = (
            r"(.+?) \* (Art\. 3º A - .+?) \* (Incluído pela Lei 8593/2019\.)"
            r" \* (Art\. 3º B - .+?) \* (Incluído pela Lei 8593/2019\.)"
        )
        split = re.fullmatch(pattern, third["text"])
        if not split:
            raise ValueError("unexpected inserted provisions in ALERJ Law 455")
        third["text"], wording_a, note_a, wording_b, note_b = split.groups()
        added_a = start_article("3-A", wording_a, [])
        added_b = start_article("3-B", wording_b, [])
        added_a["editorial_notes"] = [note_a]
        added_b["editorial_notes"] = [note_b]
        articles[3:3] = [added_a, added_b]
    if digest == PUBLIC_PROSECUTORS_382:
        article32, heading, annex = articles[-1]["text"].partition(" ANEXO I ")
        schedule, signature, _ = annex.partition(" A. DE P. CHAGAS FREITAS - Governador")
        if not heading or not signature:
            raise ValueError("unrecognized staffing annex in ALERJ Law 382")
        articles[-1]["text"] = article32
        articles.append(start_article("anexo", "ANEXO I " + schedule, []))
        for index, pattern in (
            (8, r"\*\(\s*(Nova redação dada pelo artigo 26 da Lei 1103/86)\s*\)"),
            (22, r"\*\(\s*(Revogado pelo artigo 221 da Lei Complementar 28/82)\s*\)"),
            (29, r"\*\(\s*(Nova redação dada pelo artigo 27 da Lei 1103/86)\s*\)"),
            (32, r"\*\(\s*(Nova redação dada pelo artigo 28 da Lei 1103/86)\s*\)"),
        ):
            article = articles[index]
            note = re.search(pattern, article["text"])
            if not note:
                raise ValueError("missing editorial attribution in ALERJ Law 382")
            article["text"] = " ".join((article["text"][:note.start()] + article["text"][note.end():]).split())
            article["editorial_notes"] = [note[1]]
        articles[22]["text"] = re.sub(r"\*II - \.+", "II - (Revogado)", articles[22]["text"], count=1)
    if digest == IPALERJ_BENEFITS_491:
        fourth = articles[3]
        wording, marker, note = fourth["text"].partition(" * Alterações feitas")
        if not marker:
            raise ValueError("missing amendment attribution in ALERJ Law 491")
        fourth.update(text=wording.replace(" * Parágrafo Único", " Parágrafo Único"),
                      editorial_notes=["Alterações feitas" + note])
    if digest == SPECIAL_PENSION_588:
        third = articles[2]
        note = "Revogado pelo art.1º da Lei 1592/89"
        if not third["text"].endswith(note):
            raise ValueError("missing repeal attribution in ALERJ Law 588")
        third.update(text="Art. 3º - (Revogado)", editorial_notes=[note])
    if digest in {MEIER_LODGE_639, OLDER_PERSON_DAY_682}:
        first = articles[0]
        _, marker, revised = first["text"].partition(" * Art. 1º - ")
        wording, attribution, note = revised.partition(" * ")
        expected_note = {
            MEIER_LODGE_639: "Nova redação dada pela Lei nº 693/1983.",
            OLDER_PERSON_DAY_682: "Nova redação dada pela Lei nº 4318/2004.",
        }[digest]
        if not marker or not wording or not attribution or note != expected_note:
            raise ValueError("missing replacement or amendment attribution in ALERJ article 1")
        first.update(text="Art. 1º - " + wording, editorial_notes=[note])
    if digest == FIRE_SERVICE_FUND_622:
        attribution = re.compile(r" *(?:\* )?\(([^()]+Lei 10167/(?:2023|023))\)")
        for index, count in ((0, 1), (1, 3), (5, 1)):
            article = articles[index]
            notes = attribution.findall(article["text"])
            if len(notes) != count:
                raise ValueError("missing amendment attribution in ALERJ Law 622")
            wording = attribution.sub("", article["text"])
            if index == 1:
                wording = wording.replace(" - §1º", " §1º").replace(" * §", " §")
            article.update(text=wording, editorial_notes=notes)
    if digest in {TAX_STAFF_619, ASSEMBLY_STAFF_711}:
        first = articles[0]
        note = "Revogado pela Lei 2565/96"
        if not first["text"].endswith(f"*( {note} )"):
            raise ValueError("missing first-article repeal attribution in ALERJ source")
        first.update(text="Art. 1º - (Revogado)", editorial_notes=[note])
    if digest == POLICE_FUND_600:
        annotation = re.compile(r" \(([^()]*Lei 10167/2023)\)")
        for article, count in ((articles[0], 1), (articles[2], 3)):
            notes = annotation.findall(article["text"])
            if len(notes) != count:
                raise ValueError("missing amendment attributions in ALERJ Law 600")
            wording = annotation.sub("", article["text"]).replace(" - §1º", " §1º")
            article.update(text=wording, editorial_notes=notes)
    if digest == MUNICIPAL_SEATS_541:
        second = articles[1]
        note = "Artigo revogado pelo artigo 1º da Lei 561"
        if note not in second["text"]:
            raise ValueError("missing repeal attribution in ALERJ Law 541")
        second.update(text="Art. 2º - (Revogado)",
                      editorial_notes=[note + ", de 18 de agosto de 1982"])
    if digest == BUDGET_REVISIONS_559:
        fourth = articles[3]
        _, marker, note = fourth["text"].partition(" * (")
        if not marker or note != "Revogação expressa pelo artigo 29 da Lei 1103/86)":
            raise ValueError("missing repeal attribution in ALERJ Law 559")
        fourth.update(text="Art. 4º - (Revogado)", editorial_notes=[note[:-1]])
    if digest == STAFFING_556:
        _, heading, annex = article_section[1].partition("ANEXO A QUE SE REFERE A ART.1º.")
        if not heading or not annex:
            raise ValueError("missing IASERJ staffing annex in ALERJ Law 556")
        lines = [line.strip() for line in re.findall(r"<font[^>]*>([^<]+)</font>", annex, re.I)]
        rows = [" | ".join(re.split(r" {2,}", line)) for line in lines]
        articles.append(start_article("anexo", heading + "\n" + "\n".join(rows), []))
    if digest == FORENSIC_STAFFING_550:
        first = articles[0]
        wording, marker, note = first["text"].partition(" *(")
        closing, annex_i, annexes = articles[-1]["text"].partition(" ANEXO I ")
        staffing, annex_ii, duties = annexes.partition(" ANEXO II ")
        if not all((marker, note, annex_i, staffing, annex_ii, duties)):
            raise ValueError("missing attribution or annex in ALERJ Law 550")
        first.update(text=wording, editorial_notes=[note])
        articles[-1]["text"] = closing
        articles.extend([
            start_article("anexo-i", "ANEXO I " + staffing, []),
            start_article("anexo-ii", "ANEXO II " + duties, []),
        ])
    if digest == "5846bb50ec9d53a8492aabb159dbb22618566df1efda8e9d583bc044c749e849":
        # The only schedule follows both the signature and the printed ANEXO heading.
        _, heading, schedule = article_section[1].partition('>ANEXO</font>')
        if not heading or not re.search(r"<table\b", schedule, re.I):
            raise ValueError("missing staffing schedule in ALERJ Law 245")
        articles.append(start_article("anexo", "ANEXO " + legal_text(schedule), []))
    return title, identity[1], date.isoformat(), articles, publisher_status, legal_text(re.split(r"</b>", section, maxsplit=1, flags=re.I)[-1])


# These archived headings and signature datelines agree against the catalogue field.
BUDGET_1980_CAPTURE = "fe87b291852f1e9203dc9f006d2ec2444f71bcd2f1c8868f9ef0c028357d0c56"

OPTICAL_RETAIL_652 = "207bc767192dc90208257e9ea8ac1223181f83454a54f1c93b4a085708be250c"
RED_MANTLES_654 = "88324e42e2201181728a9d060c2ec7963c51c536d29a657adadeca709868bf1b"
CIVIL_SERVICE_PAY_657 = "f90b48107fa27098b0db35dd82c4c76b5d0be57f42e908a7fb18285c94075237"
OLDER_PERSON_DAY_682 = "81b31023ee4ecb717ab20b849c81a45a6c7a9abcec8d04e36b3f0983893ed230"
PAYROLL_LEVELING_680 = "f04560468cf7103477ab21d7a4f9429793c466b3590b1053bc19375fb296e536"

SIGNED_DATES = {
    "88c3376ab556107f3e62480b4b469a88b596f68e5564a80f7c7f2723c975f082": "1983-12-21",
    PAYROLL_LEVELING_680: "1983-11-08",
    "bb665fb90811911de400d468dbce586dd611bd0facfb2a49245a9e5748ae1ec6": "1983-07-21",
    "9c28bbc7fbe86a5f37a39e47cc749baa9608020e820c964cb3b564608e74a6af": "1983-05-23",
    "69ebe9a077a6f260dd9969fbdbf7fcd8cde72c543b35924f6fcbf63adb472bbe": "1983-06-15",
    CIVIL_SERVICE_PAY_657: "1983-04-05",
    RED_MANTLES_654: "1983-01-13",
    OPTICAL_RETAIL_652: "1983-01-13",
    "635a32be80aa4668190ddab46458f4584b39485d2a76c77c615591ca783d1d64": "1982-06-30",
    "028de256f1c2f0d45e8ed2b20811732d359b79bf91605a5128e46deb8d4cb614": "1982-06-30",
    "66a7228d1a69f065e99ad9b35b9278b02b6f360f070d3d95945cff115ac87021": "1980-06-30",
    BUDGET_1980_CAPTURE: "1979-11-26",
    "890d1d800df03e7beac92f1cc0269c05f545c1d9747ec30f45d6ab00213b7164": "1979-07-06",
    "aa778fc28ea2b7ebcd402f82e009ac9f541f9076face76fce00241f24c602329": "1975-11-13",
    "2867818f34f6ab9b7901502fb90446e38a31dd2f8f8c6ac1262a2b99f68e0dac": "1975-11-24",
    "c697ee68c55c2fadb0b8a31dfef03ec98ff450f1253d070375183ff882697a82": "1978-10-03",
}


# Law 255 article 3 incorporates two pay schedules absent from the archived text.
MISSING_PAY_SCHEDULES = "3914b4980f5886c7f65fd59b04a3657b5246f64265d83a69dc061f76b1f358c9"

# Law 250/1979 moves directly from article 7 to chapter II and article 9.
MISSING_ARTICLE_8_CAPTURE = "8ca70dc33df4cd146c88b8256df0c7420ab577dafd659b295d886b6326c069bc"

# Articles 11 and 39 of Law 58/1976 refer to a staffing table absent from the capture.
MISSING_CAREER_ANNEX_CAPTURE = "71b41358c55a76fad9d4100c91ffed849b50b7c52edd1bb3dc8d955f561a73cc"

INVESTMENT_BUDGET_376 = "095b9e5d1d79feb1cbba912bd4eb48106ef55a24600f918dbbe77f084f42ccca"

INCOMPLETE_EDITION_REASONS = {
    # The operative text of Law 704 omits what the executive is authorized to establish.
    "96ec2d36ef5e2202b017eefcea5c51f0b7f8e05cb18ea4b21f463b1e4d9e3e08": "missing_article_1_authorization_object",
    # The staffing schedules in Law 699 do not reliably pair class labels with counts.
    "cf21b6794c6054c12e2e3f49e40ab354805aea4b9b16bb6659dd9e68b19ec705": "unverifiable_staffing_annex_table_alignment",
    # The 1984 budget and the 1984–1986 investment budget omit their detailed schedules.
    "2829dc69c11d53db40deb9354357850273615d49ad509acd3718ce3e9292fcc1": "missing_detailed_budget_annexes",
    "3b87b69b353a029acae72f90c0e62eb41469e7fe2e6598d79ab6a76e575a29e1": "missing_investment_budget_annexes",
    # Law 692 repeats the Article 4 deadline under one of two Article 5 labels.
    "9a1aa9a5d0f5aef37bcb40e2bf8233f80e35800027889d0929f660ba19e8ae2d": "duplicate_article_5_in_publisher_edition",
    # Law 675 opens with the promulgation formula and bill number of Law 673.
    "e9f145e1339959d6a484c70106d4b1f8f7e902c167073b2d64e3eafc8d55dfc7": "conflicting_promulgation_identity",
    # Law 674 Article 1 ends with a detached deadline fragment.
    "c7fc1c990cc89de1bed10d0c7a0d30104d38df384c64ae3b7926ce80d3d4cc25": "unverifiable_article_1_credit_deadline",
    # Law 673 Article 3 repeats the age limit from Article 2 in place of closing hours.
    "945b8b981bc49c9ae688ada9d6bfd937a0f7fbaa301f001659548369789088f8": "corrupt_article_3_opening_hours",
    # Law 658 Article 1 incorporates a pay scale missing from the published HTML.
    "adf8d3bd88d4c0051189ee7993d0439efb599a101eeecf049f7d24449f633d12": "missing_vertical_pay_scale_annex",
    # Law 628 Article 1 incorporates three staffing annexes omitted from the page.
    "90ac35f36706708c31c8cf8c093a098dcb41b624a9d5ecf729d65f5b58f55199": "missing_staffing_annexes_i_to_iii",
    # Law 616 Article 1 incorporates two staffing annexes omitted from the page.
    "5e506633a2f802ccc34d0057da587f2f57756ac1cca3cd6965ce8f144551b114": "missing_loterj_staffing_annexes",
    # Article 6 announces two teaching areas, but the capture ends its list after item I.
    "b5049155b0a6cbe19f24da3fa11d638a508f7968944a86407679065cf2266789": "article_6_item_ii_absent_from_publisher_edition",
    # Law 596 gives dimensions but omits the newsstand models required by Article 8.
    "483e3e37f08e5b32b7fce18e9eb1cf335cd27a80d4280eabcd965ba6bfce8602": "missing_newsstand_model_annexes",
    # Law 583 omits the investment schedules incorporated by Article 2.
    "30a6adf295a04c465e3a762cbdac7752247b115b9f54e00fc0d32ee0bc674a4d": "missing_investment_budget_annexes",
    # Law 582 gives the 1983 budget summary without the detailed annexes.
    "e3ab3bdaa0942eb0b029cda7fb5f29d1a8a9a05ba560fe0ce1c19fd8673e8cbc": "missing_detailed_budget_annexes",
    # Article 3, item I has a corrupt character where its staffing count should appear.
    "1710a765f45e8100366b1627c2c997a30c6043ca92332966d8b0e8d2baba808d": "unreadable_military_staffing_count",
    # The 1982 budget includes a summary, but ends before the detailed schedules.
    "afe63c331f9f55be1746dffedd15eb4790f9d8ddd3a3b96a8a20171c1b7eaac6": "missing_detailed_budget_annexes",
    # The three-year investment law ends at its signature, without integral annexes.
    "4c77f5b190062ea0b0cbee6ca085935018b607146022b3b057b71aa563d784d9": "missing_investment_budget_annexes",
    # The staffing act ends after the signature and omits Annexes I–II and Tables I–II.
    "828d6eab2a77e70ef360c46c7980b127129a3c48584c22ad21608d773c192c10": "missing_legislative_staffing_schedules",
    "2d226eac20dcb2af427cb75b580fcdf10478c061322cfcde8b934317882ca172": "military_police_statute_consolidation_requires_review",
    INVESTMENT_BUDGET_376: "missing_investment_budget_annexes",
    "e78b0ed9425ef3af27cd135cddfd5e4af1ddb64650487ea2a7506f0fd00e8b6a": "missing_penitentiary_pay_annex_i",
    "7a4c39ade501d67854dc02a7feb896672624c975e6ba8fd6160765554fb274b7": "article_2_absent_from_publisher_edition",
    # The financial code interleaves earlier provisions with amendments by
    # Laws 3506/2000 and 6072/2011, including the inserted article 169-A.
    "41119049973375e38bb7eb6fa769282169859c8fafab4c3eabd90585e876fa5a": "financial_code_amendment_versions_require_review",
    # Law 346, article 3: the Table II fire-services item ends in a colon
    # followed only by dots. Its scope requires comparison with the gazette.
    "40dd834ae112213fa43fac7c134899631a2b0931babf94898bb81b94350bdc1a": "amended_fire_services_table_requires_review",
    # Law 279 interleaves decades of replacements for military pay provisions.
    "d96f99fbf2bcac07f934a21251fd4757aba140bfd4a8ff6c1da6c7fc8048b5ee": "military_pay_versions_require_review",
    # Article 1 of Law 276 approves programs, projects and activities for
    # 1980–83. The captured edition contains only the three approving articles.
    "4649967476fabd5a5e1c743f8af8aca808da74bec4900539e1c41b8831c014ce": "approved_development_plan_not_in_capture",
    # Law 330 combines its original 40% annex with later compensation rules
    # and both versions of article 3 governing continued payment during leave.
    "66a7228d1a69f065e99ad9b35b9278b02b6f360f070d3d95945cff115ac87021": "police_gratuity_versions_require_review",
    # Law 288, article 2: the price-base provision between items II and IV
    # has no distinct amended article identified in the captured text.
    "3061d09ce2d459fe51adf7b2323a127adbbaa10c95fe6bb0c71ccb64187727da": "tax_amendment_target_requires_review",
    # Law 320 combines the original IPALERJ rules, later replacements, and editorial notes.
    "e22b382381b9e11b06bf883699a1c51a961852ec43b885aed80413937aea6a9c": "pension_amendment_versions_require_review",
    # Law 285 interleaves superseded and replacement pension provisions.
    "e15139c5203bf1be6cbada020ff2a500ea30678434c09a4ef0c6eaac2337a925": "pension_amendment_versions_require_review",
    # Law 278 incorporates the three-year allocation schedules in article 2.
    "1f3aa71103628729d2876dff32e06a20e2875ea5aac4058fe0afede39439ce99": "missing_investment_budget_annexes",
    # Law 289 article 2 incorporates Table II. The archived text ends at the signature.
    "2dbf43624e16dfbe59bf5c5009d212dfcafe5cdf68b29100c13a65892a74344f": "missing_table_ii",
    # Article 1 of Law 269 refers to its own staffing annex as well as Decree-Law 416.
    "f08696b4815b95062cf4305472680318d36490728ffa10de12b5808447a3fde4": "missing_commissioned_post_allocation_annex",
    MISSING_ARTICLE_8_CAPTURE: "article_8_absent_from_publisher_edition",
    MISSING_PAY_SCHEDULES: "missing_pay_tables_i_and_ii",
    MISSING_CAREER_ANNEX_CAPTURE: "missing_career_positions_annex",
    # Law 256 includes all three annexes, but several pay and transfer tables
    # have unequal cell line counts, and article 1 mixes superseded and amended text.
    "21188444d5e104e3769ad760145f37cbb6458ee22c0732ea63240e611688b7d3": "amended_text_and_annex_tables_require_review",
}

# The captured budget summaries end at the signatures, before the detailed annexes.
INCOMPLETE_BUDGET_CAPTURES = {
    "f662ee2e683d749994e07dd68aa1646b9d48c992a6c472b9efebc7b1be8d9bb9",
    BUDGET_1980_CAPTURE,
    "d5c4525826d748775be2e7dfe789ca876580fef95f5674d852fb1f80b57fd49d",
    "b1a5f92204455e4f5fd43535cf2d2962d3ff043848e06e3231fdf4c16e7fee85",
    "7f45e34ecf88cbe98486d9981d6f2ffd7753454b5efecbc85c1c697b9b6add83",
}



def technical_publication(body):
    """Read the publication cell in the technical sheet of an ALERJ act."""
    section = re.search(
        r'<a\s+name="_Section2"\s*>(.*?)(?=<a\s+name="_Section\d+"\s*>|\Z)',
        body.decode("cp1252"), re.I | re.S,
    )
    if not section or "Ficha Técnica" not in plain(section[1]):
        return None
    values = []
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", section[1], re.I | re.S):
        cells = [plain(cell) for cell in re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.I | re.S)]
        values.extend(value for label, value in zip(cells, cells[1:])
                      if label.casefold() == "data de publicação")
    if len(values) != 1 or not re.fullmatch(r"\d{2}/\d{2}/\d{4}", values[0]):
        return None
    try:
        # ALERJ's Domino capture formats technical sheet dates as month/day/year.
        return datetime.strptime(values[0], "%m/%d/%Y").date().isoformat()
    except ValueError:
        return None

def parse(raw_input, manifest):
    receipt = manifest["index_count_query"]["capture"]
    digest = receipt["sha256"]
    publication = None

    def extract_with_publication(body):
        nonlocal publication
        extracted = extract(body)
        publication = technical_publication(body)
        return extracted

    reason = "missing_detailed_budget_annexes" if digest in INCOMPLETE_BUDGET_CAPTURES else None
    reason = INCOMPLETE_EDITION_REASONS.get(digest, reason)
    doc, = parse_capture(raw_input, manifest, "alerjln1.alerj.rj.gov.br", "rio.de.janeiro", extract_with_publication,
                         metadata_only_reason=reason)
    if digest == "f097ab1225382794aa27316d5f369f3d4934fab890088f5360e194594de4b582":
        first = doc["articles"][0]
        wording, note = first["text"].split(" * ", 1)
        first.update(text=wording, editorial_notes=[note], history="verified", versions=[
            dict(text="Art. 1º - Fica instituído o Dia do Carteiro, a comemorar-se no dia 25 de janeiro de cada ano.",
                 effective_from="1977-01-25", effective_to="2006-08-21", status="superseded",
                 amended_by=None, evidence="commencement_clause"),
            dict(text=wording, effective_from="2006-08-22", effective_to=None, status="in_force",
                 amended_by="urn:lex:br;rio.de.janeiro:estadual:lei:2006-08-21;4826",
                 evidence="commencement_clause"),
        ])
    if digest == "01d2a633c25b4a27d6f3244641a305b463639e409fa70b62820f1fc399690c06":
        doc.update(date_source="publisher_heading", printed_signature_date="1978-01-05",
                   publisher_edition_note="O cabeçalho da Lei 227 indica 5 de janeiro de 1979. "
                                          "Ao final, junto à assinatura, consta 5 de janeiro de 1978.")
    if digest == "988156ca1f4aebdde142f4a2abae00baa0f2f6aa391fb9c4de4487fa19e4b8da":
        doc.update(date_source="publisher_heading", printed_signature_date="1979-07-26",
                   publisher_edition_note="O catálogo e o cabeçalho da Lei 254 indicam 26 de junho de 1979. "
                                          "A promulgação e a assinatura indicam 26 de julho de 1979.")
    if digest == "7996b4b55557a5f19f1942004f7e5000c0c49f5aab2f6678cbe784ab96b4a818":
        doc["publisher_edition_note"] = (
            "No art. 1º, a edição da ALERJ registra 27 (vinte e cinco) cargos de datilógrafo. "
            "Os quantitativos em algarismos são 31, 27 e 19. O total impresso é 136."
        )
    if digest == "d1a229e1887cd46657815581f777db611e4ee5003a7dd614d69ff96fc595ca03":
        doc["publisher_edition_note"] = (
            "O cabeçalho e a assinatura indicam 24 de novembro de 1979. "
            "A ficha técnica informa publicação em 25 de setembro de 1979."
        )
    if digest == "8b5d5018377a101c2afa4d6111c39c6737971de86cf7b1632e278d4f50fd0c95":
        second = doc["articles"][1]
        note = "Nova redação dada pelo artigo único da Lei 326/80"
        second.update(text=second["text"].replace(" *" + note, ""), editorial_notes=[note])
        doc["consolidated"] = True
    if digest == "9db53e0cf098a71a30d263c529e44105d38a9cc8bce836bf4ffeafb19acd9733":
        doc.update(date_source="publisher_heading", printed_signature_date="1980-09-02",
                   publisher_edition_note="O cabeçalho da Lei 347 indica 3 de setembro de 1980. "
                                          "Ao final, junto à assinatura, consta 2 de setembro de 1980.")
    if digest == "6971eff8c4cf44d3b743313eb28ad8ff9df4ce748c26c4770d07e18dd3af39d7":
        doc.update(date_source="publisher_heading",
                   publisher_edition_note="A fórmula de promulgação menciona 25 de setembro de 1980. "
                                          "O cabeçalho e a assinatura indicam 26 de setembro de 1980.")
    if digest == "7a4c39ade501d67854dc02a7feb896672624c975e6ba8fd6160765554fb274b7":
        doc.update(date_source="publisher_heading", printed_signature_date="1980-06-26",
                   publisher_edition_note="O cabeçalho indica 26 de setembro de 1980. "
                                          "A assinatura indica 26 de junho e o texto passa do art. 1º ao art. 3º.")
    if digest == "e78b0ed9425ef3af27cd135cddfd5e4af1ddb64650487ea2a7506f0fd00e8b6a":
        doc.update(date_source="publisher_heading", printed_signature_date="1980-10-06",
                   publisher_edition_note="O cabeçalho indica 6 de setembro de 1980. "
                                          "A assinatura indica 6 de outubro. Falta o Anexo I citado no art. 1º.")
    if digest in {
        "fd09e5e91a7fdc6b9881bd3f175fb2d8f1974225f367f58e3f762760e64b4c0c",
        "9afcf29ff8a7ff2ddee7ee1a1ae59805c8c54b282c0f4b3697f9cb84fe91cfdf",
    }:
        # The publisher strikes the original provision and prints its replacement
        # and attribution on the following lines. Keep the facsimile text intact.
        first = doc["articles"][0]
        _, replacement = first["text"].split(" * Art. 1º - ", 1)
        wording, attribution = replacement.rsplit(" * ", 1)
        first.update(text="Art. 1º - " + wording, editorial_notes=[attribution])
        doc["consolidated"] = True
    if digest == "40ae12d57966d86011b9ff717653b260e6e341124c98b9f081559b83a261d378":
        doc.update(date_source="publisher_heading", printed_signature_date="1980-11-03",
                   publisher_edition_note="O cabeçalho indica 31 de outubro de 1980. "
                                          "Ao final, junto à assinatura, consta 3 de novembro de 1980.")
    if digest == "b6d46c9f484f3364b881766ece26b682561395a5b88072f15336e11cb93185b7":
        # ALERJ strikes the former §1º and article 3 caput. The subsequent
        # paragraphs in both articles belong to the consolidated edition.
        first, third = doc["articles"][0], doc["articles"][2]
        opening, _, replacement = first["text"].split(" §1º - ")
        first["text"] = opening + " §1º - " + replacement
        third["text"] = third["text"].split(" * Art. 3º - ", 1)[1]
        third["text"] = "Art. 3º - " + third["text"]
        note = "Nova redação dada pela Lei nº 555/1982."
        for article in (first, third):
            article["text"] = article["text"].replace(" * " + note, "")
            article["editorial_notes"] = [note]
        doc["consolidated"] = True
    if digest == "b82aafcf82a88fdea4abb5e95319703b99dd7fdc65a20c044379f6a76fe07a67":
        doc.update(date_source="publisher_heading", printed_signature_date="1980-03-26",
                   publisher_edition_note="O cabeçalho indica 4 de dezembro de 1980. A assinatura indica "
                                          "26 de março e a ficha técnica registra publicação em 5 de dezembro.")
    if digest == "395eea665c6a6272f50515f53ddc0009969ce07140bb6039a5eaba00ca56406b":
        doc.update(date_source="publisher_heading", printed_signature_date="1980-03-26",
                   publisher_edition_note="O cabeçalho indica 26 de dezembro de 1980. "
                                          "A assinatura indica 26 de março de 1980.")
    if digest == CRAFT_WEEK_403:
        doc["consolidated"] = True
        for article in doc["articles"]:
            article["text"] = article["text"].removesuffix(" (NR)")
            article["editorial_notes"] = ["Nova redação dada pela Lei nº 5463/2009."]
    if digest == "857de15e664cc9780c9a4e6aa2e609466e5243f917a26065a17ed19171f24136":
        doc.update(date_source="publisher_heading", printed_signature_date="1998-01-19",
                   publisher_edition_note="O cabeçalho e a fórmula de promulgação indicam 15 de janeiro de 1981. "
                                          "O fecho da edição indica 19 de janeiro de 1998.")
    if digest == "1ee4ce939718dd3e63bc70022552c37c90eef213df3bbf37fe997d05e68c34f3":
        doc.update(date_source="publisher_catalogue", printed_signature_date="1981-01-19",
                   publisher_edition_note="O catálogo indica 15 de janeiro de 1981. O cabeçalho e a fórmula "
                                          "de promulgação indicam 15 de janeiro de 1980. A assinatura indica "
                                          "19 de janeiro de 1981 e a ficha técnica registra publicação em 26 de janeiro de 1981.")
    if digest == "0a23ac36bed59158b13ce6c8e8ad74df8e180edc81c960681d7d0d8361c23412":
        doc.update(date_source="publisher_heading", printed_signature_date="1981-04-03",
                   publisher_edition_note="O cabeçalho indica 2 de abril de 1981. "
                                          "O fecho datado junto à assinatura indica 3 de abril de 1981.")
    if digest == "3c0edb4e6ed47b1fcb26052f9ab7d378aa1aaa030d0b7d5d33bb232725ef1888":
        second = doc["articles"][1]
        opening, marked = second["text"].split(" VI - ", 1)
        _, replacement = marked.rsplit(" * VI - ", 1)
        wording, attribution = replacement.rsplit(" * ", 1)
        second.update(text=opening + " VI - " + wording, editorial_notes=[attribution])
        doc["consolidated"] = True
    if digest == "09c7995928871154d465594ef53dd0087250830391e433f5c2efa6ced2ea792a":
        doc.update(date_source="publisher_heading", printed_signature_date="1981-04-03",
                   publisher_edition_note="O cabeçalho indica 9 de abril de 1981. "
                                          "O fecho datado junto à assinatura indica 3 de abril de 1981.")
    if digest == CIVIL_PROMOTION_423:
        seventh, eighth = doc["articles"][6:8]
        _, repeal = seventh["text"].split(" * Revogado expressamente", 1)
        seventh["text"] = "Art. 7º - Revogado expressamente" + repeal
        opening, amended = eighth["text"].split(" § 2º - ", 1)
        _, amended = amended.split(" * § 2º - ", 1)
        wording, attribution = amended.rsplit(" *( ", 1)
        eighth.update(text=opening + " § 2º - " + wording, editorial_notes=[attribution.rstrip(" )")])
        doc["consolidated"] = True
    if digest == "d1907dc2ffa1073e48b7057117a4dbe70b09d23d6acb75814caf2b6bb0153fbf":
        doc.update(date_source="publisher_heading", printed_signature_date="1981-06-29",
                   publisher_edition_note="O cabeçalho indica 26 de junho de 1981. "
                                          "O fecho datado junto à assinatura indica 29 de junho de 1981.")
    if digest == "c884c219d6e018c050257cf35db9de50c376210a598b24585bdd8331d1e099cb":
        doc["publisher_edition_note"] = (
            "A ementa identifica a Associação dos Antigos Alunos da Escola de Comunicação da UFRJ. "
            "O art. 1º traz a denominação Associação da Universidade Federal do Rio de Janeiro."
        )
    if digest == "f692ba2b6ca496ea7ef48552687f5e0259abc1ad51ed4e4f9dc174ab28b2ef8b":
        doc.update(date_source="publisher_heading", printed_signature_date="1981-07-31",
                   publisher_edition_note="O cabeçalho e o catálogo indicam 30 de junho de 1981. "
                                          "A fórmula de promulgação indica 30 de julho e a assinatura, 31 de julho. "
                                          "A ficha técnica registra publicação em 19 de agosto de 1981.")
    if digest == INVESTMENT_BUDGET_376:
        doc.update(date_source="publisher_heading", printed_signature_date="1980-11-20",
                   publisher_edition_note="O cabeçalho indica 27 de novembro de 1980. A assinatura indica 20 de novembro "
                                          "e a ficha técnica registra publicação em 21 de novembro. "
                                          "Faltam os anexos de financiamento citados no art. 2º.")
    if digest == PAY_CEILING_374:
        fifth = doc["articles"][4]
        _, note = fifth["text"].rsplit("* - (", 1)
        fifth["text"] = "Art. 5º - " + note.rstrip(")")
        doc["consolidated"] = True
    if digest == FUNARJ_291:
        doc["consolidated"] = True
        first = doc["articles"][0]
        first["editorial_notes"] = re.findall(r"\*\( ([^)]*Lei 310/80)\)", first["text"])
        first["text"] = re.sub(r" \*\( [^)]*Lei 310/80\)", "", first["text"])
        # Keep the exception attached to the museum item in article 3 so that
        # consumers displaying article text also see the limit on the transfer.
    if digest == "eebd94cc0dcdc12c133f38a7892f846e2280b9f92d259332e50850b4ec4b4293":
        first = doc["articles"][0]
        wording, note = first["text"].split("*( ", 1)
        first.update(text=wording.rstrip(), editorial_notes=[note.rstrip(" )")])
        doc["consolidated"] = True
    if digest == TAX_CONTEST_283:
        first = doc["articles"][0]
        wording, note = first["text"].split("*(Parágrafo acrescentado pelo ")
        first.update(text=wording.rstrip(), editorial_notes=["Parágrafo acrescentado pelo " + note.rstrip(")")])
        doc["consolidated"] = True
    if digest == "63f006797082d3de0a42d6d0b5ce0c1487b649b5e195271ef7d80bcc6a32f151":
        doc.update(date_source="publisher_heading", printed_signature_date="1981-11-06",
                   publisher_edition_note="O cabeçalho e o cadastro indicam 3 de novembro de 1981. "
                                          "O fecho indica 6 de novembro, e a ficha técnica registra publicação em 9 de novembro.")
    if digest == MILITARY_AGE_LIMITS_467:
        doc.update(date_source="publisher_heading", printed_signature_date="1981-10-21",
                   publisher_edition_note="O cabeçalho e o cadastro indicam 23 de outubro de 1981. "
                                          "A assinatura impressa indica 21 de outubro.")
    if digest == ASSEMBLY_PROMULGATION_400:
        doc.update(date_source="publisher_heading", printed_signature_date="1981-01-06",
                   publisher_edition_note="O cabeçalho e a fórmula de promulgação identificam a lei "
                                          "como de 5 de janeiro de 1981. A assinatura é de 6 de janeiro.")
    if digest == PUBLIC_PROSECUTORS_382:
        doc.update(date_source="publisher_heading", printed_signature_date="1980-12-26",
                   publisher_edition_note="O cabeçalho e o cadastro indicam 1º de dezembro de 1980. "
                                          "O fecho indica 26 de dezembro, e a ficha técnica informa publicação em 29 de dezembro.")
    if digest in {PUBLIC_PROSECUTORS_382, VETERANS_DAY_390, POLICE_MEDALS_455, MILITARY_STAFFING_544, BUDGET_REVISIONS_559, MUNICIPAL_SEATS_541, IPALERJ_BENEFITS_491, SPECIAL_PENSION_588, POLICE_FUND_600, TAX_STAFF_619, FIRE_SERVICE_FUND_622, MEIER_LODGE_639, OLDER_PERSON_DAY_682, PENSION_REVIEW_708, ASSEMBLY_STAFF_711}:
        doc["consolidated"] = True
    if digest == FIRE_BRIGADE_558:
        doc["publisher_edition_note"] = (
            "A ementa indica o Decreto-Lei nº 391. O art. 1º imprime «39111»."
        )
    if digest == SPLIT_HEADING_552:
        doc["publisher_edition_note"] = (
            "A edição da ALERJ imprime marcas vermelhas «V» após trechos dos arts. 1º a 4º. "
            "A captura não identifica o significado dessas marcas."
        )
    if digest == SPLIT_HEADING_553:
        doc.update(date_source="publisher_heading", printed_signature_date="1982-07-09",
                   publisher_edition_note="O cabeçalho e o cadastro indicam 8 de julho de 1982. "
                                          "O fecho indica 9 de julho, e a ficha técnica registra publicação em 19 de julho.")
    if digest == "916fe6e98d010f33be0ac4a7930b54995c63c26365f5e8c411053c86c7929cb5":
        doc.update(date_source="publisher_heading", printed_signature_date="1982-12-23",
                   publisher_edition_note="O cabeçalho e o cadastro indicam 23 de setembro de 1982 e a "
                                          "ficha técnica indica publicação no dia seguinte. O fecho indica 23 de dezembro.")
    if digest == "1c0297afe617c159b466f862e6eaa684ad31c587b75a64e8b4908aa13c39a208":
        doc["publisher_edition_note"] = (
            "A ficha registra 8 de julho de 1999 no campo de publicação de partes vetadas. "
            "O texto capturado não identifica partes vetadas."
        )
    if digest in {
        "7427d1027bee43794f94231fee7deb5e602952cc247d9dc598a6701dadc06295",
        "c90fc2607e8ccbf467890fe2e91629dcc38b7db085d329547963dce234a152d7",
        "8b1a76c7fd1a42d5fd5afa9f455881c20f96be59b569e3308c5d9e308fc24981",
    }:
        doc.update(date_source="publisher_heading", printed_signature_date="1982-09-29",
                   publisher_edition_note="O cabeçalho e o cadastro indicam 28 de setembro de 1982. "
                                          "O fecho e a ficha técnica de publicação indicam 29 de setembro.")
    if digest == "dbd0f50eba5340e1e732c6361ea9d1b9b2db219067132785579dcd27793375ec":
        doc.update(date_source="publisher_heading", printed_signature_date="1980-10-21",
                   publisher_edition_note="O cabeçalho e o cadastro indicam 21 de outubro de 1982. "
                                          "O fecho indica 21 de outubro de 1980.")
    if digest == "3f34b198b5b45d4cbb0807b70a073cf42df2f13bb47c10d2d1336fd10800353d":
        doc.update(
            date_source="publisher_heading", printed_signature_date="1982-12-21",
            publisher_edition_note=(
                "O cabeçalho e a fórmula de promulgação indicam 20 de dezembro de 1982. "
                "O fecho indica 21 de dezembro de 1982. A ficha técnica informa publicação em "
                "22 de dezembro de 1981, antes da promulgação; publicação e vigência permanecem sem confirmação."
            ),
        )
    if digest in {
        "f2563b7bb084e35d600c852fead4fe601c5d2fa7f570c16d6bd04bdbad8fcec7",
        "8b0c670faac306ca6ece4964a3561097887eb02259e996b8853d0f8cb44c6aa0",
        "5993a3c882faf2fddd46418e66f039149151ed6e8b8a4f2e1da384b9b9320f62",
        "acd75aa74c1366699916c9ba0582e948eb4a38c309a863c82a054e6045b0076b",
    }:
        doc.update(
            date_source="publisher_heading", printed_signature_date="1982-12-21",
            publisher_edition_note=(
                "O cabeçalho e a fórmula de promulgação indicam 20 de dezembro de 1982. "
                "O fecho indica 21 de dezembro de 1982."
            ),
        )
    if digest in {
        "47d0e1afb9003c4c4fec0a0a2a20ab190459e9741fce8cf016b5a823ddac4bc6",
        "03db617a430d8462520c2f4b042633950cb982d662c79a13ff05d2473a901403",
        MEIER_LODGE_639,
        "c84996db410d44d3bc61df511c046137a872d4d3d3a1584ec67c31f2e16e6037",
    }:
        doc.update(
            date_source="publisher_heading", printed_signature_date="1982-12-27",
            publisher_edition_note=(
                "O cabeçalho e a fórmula de promulgação indicam 23 de dezembro de 1982. "
                "O fecho indica 27 de dezembro de 1982."
            ),
        )
    if digest == "4d3ada9f1366011a0a3bdcb5ab49f00fe4a85ec61c8113c1f9fd52c75247d349":
        doc.update(
            date_source="publisher_heading", printed_signature_date="1983-01-03",
            publisher_edition_note=(
                "O cabeçalho e a fórmula de promulgação indicam 30 de dezembro de 1982. "
                "O fecho indica 3 de janeiro de 1983. A ficha técnica informa publicação em "
                "6 de janeiro de 1982, antes da promulgação; publicação e vigência permanecem sem confirmação."
            ),
        )
    if digest in {
        "2ba6b19c7d6b8ca3375ec8a347b56a79c984713dbe9bc82c9648d7525ba63f6e",
        "b35b09d9597e1a66815d8878305342d29cb1018edf74bfe43a489578fec0b861",
        "57b4bd198bc634634d9c556824c3d75b6cab82a51bfb60b2a1f02662aaf00157",
        "f25f59b5c57147d3c088b4bd1d4654b9b312645b779bc4e0f4afbe850721f676",
        "89a13585a6e5026ec99a7abdbf09f3b2b82907012770f226f74d17681742616e",
    }:
        doc.update(
            date_source="publisher_heading", printed_signature_date="1983-01-03",
            publisher_edition_note=(
                "O cabeçalho e a fórmula de promulgação indicam 30 de dezembro de 1982. "
                "O fecho indica 3 de janeiro de 1983."
            ),
        )
    if digest in {
        "7d4d75fa20d31ab0d6f68743a57d203a99c1f58d39c7252baaf5b7aff15b50be",
        "d8c7579fe864951b60474aa5a8d33329f25198dc13c6245ab269f247bc87aa7c",
        "51b849c7fcafa267f9d3e617be5f0a0a4290ea788c662ec72ec6b5814ce8a524",
        "95ec066647aa91e142eaa9168ba0737767115625c0b166e375908c286f66d117",
    }:
        doc.update(
            date_source="publisher_heading", printed_signature_date="1983-01-14",
            publisher_edition_note=(
                "O cabeçalho e a fórmula de promulgação indicam 13 de janeiro de 1983. "
                "O fecho indica 14 de janeiro de 1983."
            ),
        )
    date_source = "signed_original"
    signed = SIGNED_DATES.get(digest)
    if digest == RED_MANTLES_654:
        date_source = "publisher_heading"
        doc.update(
            printed_signature_date="1983-01-14",
            publisher_edition_note=(
                "O cadastro indica 6 de janeiro de 1983. O cabeçalho e a fórmula de promulgação "
                "indicam 13 de janeiro de 1983, e o fecho indica 14 de janeiro de 1983."
            ),
        )
    if digest == OPTICAL_RETAIL_652:
        date_source = "publisher_heading"
        doc.update(
            printed_signature_date="1983-01-14",
            publisher_edition_note=(
                "O cadastro indica 17 de fevereiro de 1983. O cabeçalho e a fórmula de promulgação "
                "indicam 13 de janeiro de 1983, e o fecho indica 14 de janeiro de 1983."
            ),
        )
    if digest in {
        "e85440a55e24e345faae4e3e2a6c1606728e5426b077a1f737629a1dce923556",
        "d030ba639af8a0a6191e5d8b6bdd8d2d8ec89e63f677f27bb9a7adf837fe2ab6",
    }:
        # Both the promulgation and the heading identify the act as June 30.
        signed = "1980-06-30"
        date_source = "publisher_heading"
        doc["printed_signature_date"] = "1980-07-03"
    if digest == "6460cced9cc9ae194da3a728f95adf4651034c647c699b24ae2eb7f8d64a5a38":
        doc.update(
            date_source="publisher_heading",
            printed_signature_date="1983-06-30",
            publisher_edition_note=(
                "O cabeçalho e a fórmula de promulgação indicam 29 de junho de 1983. "
                "O fecho indica 30 de junho de 1983."
            ),
        )
    if digest == "724969d945f415e337477437aa634747af803cf6c4be3d362f5fb08caf4dc382":
        signed = "1983-09-06"
        date_source = "publisher_heading"
        doc.update(
            printed_signature_date="1983-09-08",
            publisher_edition_note=(
                "O cadastro indica 30 de agosto de 1983. O cabeçalho indica 6 de setembro "
                "de 1983, e o fecho indica 8 de setembro de 1983."
            ),
        )
    if digest == "9492da9d0c2b58b38146351cab126c47907f34a87591e4acdf09fbc897e8e7db":
        doc.update(
            date_source="publisher_heading",
            printed_signature_date="1983-11-08",
            publisher_edition_note=(
                "O cabeçalho e a fórmula de promulgação indicam 7 de novembro de 1983. "
                "O fecho indica 8 de novembro de 1983."
            ),
        )
    if digest == OLDER_PERSON_DAY_682:
        signed = "1983-11-18"
        date_source = "publisher_heading"
        doc.update(
            printed_signature_date="1983-11-20",
            publisher_edition_note=(
                "O cabeçalho indica 18 de novembro de 1983. O fecho indica 20 de novembro, "
                "e o cadastro indica 2 de dezembro de 1983."
            ),
        )
    if digest in {SCIENCE_PROGRAM_696, ABOLITION_OBSERVANCE_697}:
        doc.update(
            date_source="publisher_heading",
            printed_signature_date="1983-12-14",
            publisher_edition_note=(
                "O cabeçalho e a fórmula de promulgação indicam 13 de dezembro de 1983. "
                "O fecho indica 14 de dezembro de 1983."
            ),
        )
    if digest == "3439a429999a8e2743f6d4b4998f0e927d9be5277ef40a205e53a1480162e957":
        signed = "1983-12-14"
        date_source = "publisher_heading"
        doc["publisher_edition_note"] = (
            "O cabeçalho indica 14 de dezembro de 1983. A fórmula de promulgação indica "
            "13 de dezembro, e o cadastro, 7 de dezembro. O fecho informa apenas o mês e o ano."
        )
    if digest == "bc75edc9b22e4b0f2bfd3d86a4b3dcba3fc81f4330946394e6ac25e99b337791":
        doc.update(
            date_source="publisher_heading",
            printed_signature_date="1984-12-21",
            publisher_edition_note=(
                "O cabeçalho e o cadastro indicam 21 de dezembro de 1983. O fecho indica "
                "21 de dezembro de 1984, após a publicação de 22 de dezembro de 1983."
            ),
        )
    if signed and signed != doc["date"]:
        doc["catalogue_date"] = doc["date"]
        doc["date_source"] = date_source
        doc["id"] = f"urn:lex:br;rio.de.janeiro:estadual:lei:{signed};{doc['number']}"
        doc["date"] = signed
    if publication and publication >= doc["date"]:
        doc.update(publication_date=publication, publication_source=receipt["url"] + "#_Section2")
        if not doc["consolidated"] or digest in {TAX_STAFF_619, FIRE_SERVICE_FUND_622, MEIER_LODGE_639, OLDER_PERSON_DAY_682}:
            doc.update(publication_clause(doc["articles"], publication))
        if digest == PENSION_REVIEW_708:
            clause = doc["articles"][-1]["text"].replace("data da sua publicação", "data de sua publicação", 1)
            doc.update(publication_clause([{"text": clause}], publication))
        if digest == ABOLITION_OBSERVANCE_697:
            opening = doc["articles"][-1]["text"].split(" revogadas", 1)[0]
            doc.update(publication_clause([{"text": opening}], publication))
        if digest == CIVIL_SERVICE_PAY_657:
            clause = doc["articles"][-1]["text"].partition(", independentemente de qualquer apostila")[0]
            doc.update(publication_clause([{"text": clause.replace("a partir de", "a contar de", 1)}], publication))
        if digest in {PAYROLL_LEVELING_680, ASSEMBLY_STAFF_711}:
            opening, _, _ = doc["articles"][-1]["text"].partition(", revogadas")
            doc.update(publication_clause([{"text": opening}], publication))
        if digest == "333161758997bbd2b57e5fc0d8e5388cd165ebb3e168941bfa344f0bfd4857d6":
            opening, _, _ = doc["articles"][-1]["text"].partition(", revogadas")
            doc.update(publication_clause([{"text": opening}], publication))
        if digest in {
            "aae598a5d431834e730deb2aa80bc1ee9252402f521b70301ff0e8541b91dd16",
            "5d556da2cef0d6d85ab626383b37fadbae128f007236ef0abb14bd047eca53b5",
        }:
            # The commencement formula precedes distinct repeal and regulatory provisions.
            opening = doc["articles"][-1]["text"].split(", revogad", 1)[0]
            doc.update(publication_clause([{"text": opening}], publication))
        if digest == PROSECUTOR_FINANCE_624:
            # Article 7 follows the fixed commencement date with a separate repeal.
            opening, _, _ = doc["articles"][-1]["text"].partition(", revogadas as disposições em contrário")
            doc.update(publication_clause([{"text": opening}], publication))
    if digest == SPECIAL_PENSION_588:
        doc.update(commencement_date="1982-10-22", retroactive_effects_from="1975-07-17")
    if digest == ADMIN_APPEALS_598:
        doc["publisher_edition_note"] = (
            "O art. 3º imprime «Esta Lei entrará em vigor. 1º de janeiro de 1983», "
            "com ponto entre a fórmula de vigência e a data."
        )
    if digest == "2298bde2416c4b7e8d093182fb785202c424cc0205ffd8ae077e3a54b1dd8e77":
        doc["publisher_edition_note"] = (
            "A ficha da ALERJ registra republicação em 12 de setembro de 1983."
        )
    if digest == "ad58bc2b401151c307247ab38ab2dfa8f1ae7fa91d48f93ed2015895d671f47f":
        doc["publisher_edition_note"] = (
            "O art. 1º fixa 450 segundos-tenentes. As lotações impressas no art. 2º somam 449."
        )
    if digest == "88c3376ab556107f3e62480b4b469a88b596f68e5564a80f7c7f2723c975f082":
        doc["publisher_edition_note"] = (
            "A captura contém os artigos da lei. O Plano de Desenvolvimento Econômico e Social "
            "de 1984 a 1987, referido no art. 1º, não consta da edição."
        )
    label = doc["status"]
    doc["status"] = verified(label)
    if label:
        doc["status_evidence"] = evidence(manifest["index_count_query"]["capture"], "Texto da Lei", label)
    return [doc]


def parse_inventory(raw_input, manifest):
    from pathlib import Path
    from overlay.ingest.core.runner import InventoryResult

    if not isinstance(raw_input, (str, Path)) or not Path(raw_input).is_dir():
        return InventoryResult(1, parse(raw_input, manifest), index_count=1)
    root = Path(raw_input)
    if (root / "index.json").is_file():
        return _parse_archive(root, manifest)

    # The source manifest combines the independent 2024 act with the numbered
    # acts in the 1975 archive. The raw inventory audit retains the 0/0 placeholder.
    query = manifest["index_count_query"]
    historical = _parse_archive(root / query["historic_archive"], manifest, numbered_only=True)
    captures = [query["capture"], *query.get("additional_captures", [])]
    documents = []
    for receipt in captures:
        per_act = {**manifest, "index_count_query": {"capture": receipt}}
        documents.extend(parse(root / receipt["filename"], per_act))
    documents.extend(historical.documents)
    if len({d["id"] for d in documents}) != len(documents):
        raise ValueError("overlapping law identities in ALERJ act corpora")
    count = historical.inventory_count + len(captures)
    return InventoryResult(count, documents, historical.failures, index_count=count)


def _parse_archive(root, manifest, numbered_only=False):
    import json
    from overlay.ingest.core.publisher_archive import observe
    from overlay.ingest.core.runner import FailedRecord, InventoryResult
    from overlay.ingest.parsers.rj_estadual.inventory import DOC
    from overlay.ingest.parsers.rj_estadual.acquire import ORIGIN

    planned = json.loads((root / "index.json").read_bytes())
    if numbered_only:
        planned = {key: entry for key, entry in planned.items()
                   if not (entry.get("number") == "0" and entry.get("year") is None)}
    documents = []
    failures = []
    for key, entry in planned.items():
        url = entry["url"]
        try:
            match = DOC.fullmatch(url.removeprefix(ORIGIN))
            if not match or match[1].lower() != key:
                raise ValueError("ALERJ link differs from publisher ID")
            receipt = json.loads((root / "receipts" / (key + ".json")).read_bytes())
            per_act = {**manifest, "index_count_query": {"capture": receipt}}
            doc, = observe(root, key, url, None, lambda b: parse(b, per_act))
            if doc["number"] != entry["number"] or int(doc["date"][:4]) != entry["year"]:
                raise ValueError("ALERJ identity differs from its index")
            documents.append(doc)
        except (OSError, KeyError, ValueError) as exc:
            failures.append(FailedRecord(key, str(exc), url))
    from .identity import merge_verified_aliases

    documents = merge_verified_aliases(documents)
    _apply_verified_payroll_repeal(root, documents)
    _apply_funarj_transfer_history(root, documents)
    count = len(documents) + len(failures)
    return InventoryResult(count, documents, failures, index_count=count)


def _apply_verified_payroll_repeal(root, documents):
    from overlay.ingest.core.publisher_archive import observe

    by_digest = {doc["capture"]["sha256"]: doc for doc in documents}
    act = by_digest.get("cd81f1234992f8dd5bf608a535185fe7437b990831208979b6d4fb890ce412c0")
    repeal = by_digest.get("929d827a0b802a7772433539a5b8a0bc53f5af0a7e649303cea669e1958b35ba")
    if not act or not repeal:
        return

    def original_fifth_article(raw):
        text = plain(raw.decode("cp1252"))
        start = text.index("Art. 5º - O reforço")
        end = text.index("Art. 6º -", start)
        return re.sub(r"\s*\*\s*\(Parágrafos revogados pela Lei 271/79\s*\)", "",
                      text[start:end]).replace("* ", "").strip()

    key = act["source_url"].split("/")[-1].split("?")[0].lower()
    prior = observe(root, key, act["source_url"], None, original_fifth_article)
    article = act["articles"][4]
    # The ALERJ ficha records republication on May 2. November 15 is the
    # repealer's publication and commencement, distinct from its signature.
    article.update(history="verified", versions=[
        dict(text=prior, effective_from="1979-05-02", effective_to="1979-11-14",
             status="superseded", amended_by=None, evidence="publication"),
        dict(text=article["text"], effective_from="1979-11-15", effective_to=None,
             status="in_force", amended_by=repeal["id"], evidence="commencement_clause"),
    ])


def _apply_funarj_transfer_history(root, documents):
    by_digest = {doc["capture"]["sha256"]: doc for doc in documents}
    act = by_digest.get(FUNARJ_291)
    amendment = by_digest.get("83207cb7cf34c85d139c1c0303a1a4a4c8f5606d14b7c7a56bbe617d82e183da")
    if not act or not amendment:
        return
    from overlay.ingest.core.publisher_archive import observe

    def original_school_provision(raw):
        # Blue type marks the replacements and credits. The struck text is the
        # former caput and school list; the intervening paragraphs are shared.
        html = raw.decode("cp1252")
        start = html.index('<b><s><font face="Arial">Art. 1º')
        end = html.index('<b><font face="Arial">Art. 2º', start)
        fragment = re.sub(r'<font color="#0000FF"[^>]*>.*?</font>', "", html[start:end], flags=re.S | re.I)
        return legal_text(fragment)

    key = act["source_url"].split("/")[-1].split("?")[0].lower()
    original = observe(root, key, act["source_url"], None, original_school_provision)
    # Article 1 of Law 310 removes the youth centre on publication. Article 3
    # authorizes a rename. The executive implementation date is not established.
    act["articles"][0].update(history="verified", versions=[
        dict(text=original, effective_from="1979-12-11", effective_to="1980-03-26",
             status="superseded", amended_by=None, evidence="publication"),
    ])
    article = act["articles"][2]
    exception = amendment["articles"][1]["text"].split(" - ", 1)[1]
    note = " *(Lei 310/80, Art. 2º-" + exception
    if article["text"].count(note) != 1:
        raise ValueError("FUNARJ transfer note differs from the signed amending provision")
    # The publisher repeats the identical museum list item with an asterisk.
    # Article 2 excludes only the real property. Both laws commence on publication.
    prior = article["text"].replace(note, "").replace("; * 5 - Museu", "; 5 - Museu")
    article.update(history="verified", versions=[
        dict(text=prior, effective_from="1979-12-11", effective_to="1980-03-26",
             status="superseded", amended_by=None, evidence="publication"),
        dict(text=article["text"], effective_from="1980-03-27", effective_to=None,
             status="in_force", amended_by=amendment["id"], evidence="commencement_clause"),
    ])


def parse_snapshot(raw_input, manifest):
    from pathlib import Path
    from .catalogue import catalogue_snapshot

    acts = parse_inventory(raw_input, manifest)
    if isinstance(raw_input, (str, Path)) and (Path(raw_input) / manifest["index_count_query"]["historic_archive"]).is_dir():
        return catalogue_snapshot(acts, manifest)
    return acts, {"status": "partial", "eligible_observed": acts.inventory_count}
