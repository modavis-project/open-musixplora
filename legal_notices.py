"""Provider information and privacy notices for the catalogue and Portable."""

from html import escape

CONTROLLER = (
    '<address>Dominik Ukolov<br>Inselplatz 5<br>07743 Jena<br>Deutschland / Germany'
    '<br><a href="mailto:dominik.ukolov@uni-jena.de">dominik.ukolov@uni-jena.de</a></address>'
)
PATHS = {
    "de": {"privacy": "datenschutz", "imprint": "impressum"},
    "en": {"privacy": "privacy", "imprint": "imprint"},
}
TITLES = {
    "de": {"privacy": "Datenschutz", "imprint": "Impressum"},
    "en": {"privacy": "Privacy notice", "imprint": "Legal notice"},
}


def footer(lang, *, static=False, prefix=""):
    current = ' data-current' if not static and not prefix else ''
    return "".join(
        '<a href="' + prefix + (topic + '-' + lang + '.html' if static else '/' + lang + '/' + PATHS[lang][topic])
        + '"' + current + ' lang="' + lang + '">' + TITLES[lang][topic] + '</a>'
        for topic in ("imprint", "privacy")
    )


def render(lang, topic, *, static=False):
    title = TITLES[lang][topic]
    if lang == "de":
        controller_heading = "Verantwortlich für die Verarbeitung" if topic == "privacy" else "Anbieter und Kontakt"
    else:
        controller_heading = "Data controller" if topic == "privacy" else "Provider and contact"
    body = f'<h1>{title}</h1><h2>{controller_heading}</h2>{CONTROLLER}'
    if topic == "imprint":
        return title, body + (
            '<p>openMusiXplora ist ein Forschungsangebot von MODAVIS.</p>'
            if lang == "de" else '<p>openMusiXplora is a MODAVIS research service.</p>'
        )
    return title, body + (privacy_de(static) if lang == "de" else privacy_en(static))


def privacy_de(static):
    hosting = (
        'Wird diese Portable-Ausgabe über das Internet bereitgestellt, verarbeitet der jeweilige '
        'Webhost Verbindungsdaten zur Auslieferung. Beim Öffnen der Dateien auf dem eigenen '
        'Rechner ist dafür keine Verbindung zu MODAVIS nötig.'
        if static else
        'Beim Abruf verarbeitet der Server die IP-Adresse und technische Angaben zur Anfrage, um '
        'die Website, die API und Downloads sicher und zuverlässig bereitzustellen. Das Angebot '
        'wird bei Hostinger gehostet. Die Anwendung und der Reverse-Proxy führen keine allgemeinen '
        'Zugriffsprotokolle. Bei Störungen können technische Fehlerprotokolle Verbindungs- und '
        'Anfragedaten enthalten. Solche Daten werden für die Fehleranalyse und den sicheren '
        'Betrieb verarbeitet und nur so lange aufbewahrt, wie es hierfür erforderlich ist. '
        'Rechtsgrundlage ist Art. 6 Abs. 1 lit. f DSGVO.'
    )
    source = 'edition-description-de.html' if static else '/de/downloads'
    return (
        '<h2>Aufruf und Hosting</h2><p>' + hosting + '</p>'
        '<h2>Cookies und Browser-Speicher</h2><p>Dieses Angebot setzt keine Cookies '
        'und speichert keine Einstellungen im Browser-Speicher. Es verwendet weder '
        'Webanalyse noch Werbung. Für den Zugriff ist kein Konto erforderlich.</p>'
        '<h2>Personenbezogene Angaben im Datenbestand</h2>'
        '<p>Der Datenbestand beruht auf dem erhaltenen musiXplora-Export und weiteren dokumentierten '
        'Quellen. Er umfasst unter anderem Namen, Tätigkeiten und biografische Angaben und dient '
        'der Musik- und Instrumentenforschung. Das berechtigte Interesse an der '
        'Verarbeitung personenbezogener Angaben liegt im Erhalt und im wissenschaftlichen Nachweis '
        'dieser Quellen (Art. 6 Abs. 1 lit. f DSGVO). Diese Angaben werden für ihren dokumentierten '
        'Forschungszweck vorgehalten und auf erforderlichen Umfang sowie fortbestehenden Zweck geprüft. '
        f'Angaben zu Herkunft und Umfang finden Sie bei der <a href="{source}">Datenausgabe</a>. '
        'Bei Fragen zu einem Eintrag können Sie seine Kennung an die oben genannte Adresse senden.</p>'
        '<h2>Kontakt und externe Angebote</h2><p>Wenn Sie uns per E-Mail kontaktieren, werden '
        'Ihre Adresse und Nachricht für die Bearbeitung verarbeitet und nur so lange aufbewahrt, '
        'wie es dafür oder zur Erfüllung gesetzlicher Pflichten erforderlich ist. Rechtsgrundlage '
        'ist Art. 6 Abs. 1 lit. f DSGVO oder bei vertragsbezogenen Anfragen Art. 6 Abs. 1 lit. b DSGVO. '
        'Wenn Sie einen externen Link öffnen oder ein extern bereitgestelltes Archiv abrufen, '
        'gelten für diesen Abruf die Datenschutzinformationen des jeweiligen Anbieters.</p>'
        '<h2>Ihre Rechte</h2><p>Sie können unter den gesetzlichen Voraussetzungen Auskunft, Berichtigung, '
        'Löschung, Einschränkung der Verarbeitung oder Datenübertragbarkeit verlangen. Sie können '
        'nach Art. 21 DSGVO einer Verarbeitung auf Grundlage berechtigter Interessen widersprechen. '
        'Sie haben das Recht, sich bei einer Datenschutzaufsichtsbehörde zu beschweren, etwa beim '
        '<a href="https://www.tlfdi.de/kontakt/">Thüringer Landesbeauftragten für den Datenschutz '
        'und die Informationsfreiheit</a>.</p>'
    )


def privacy_en(static):
    hosting = (
        'When this Portable edition is served online, the site host processes connection data to '
        'deliver the requested files. Opening the files on your own computer does not require a '
        'connection to MODAVIS.'
        if static else
        'The server processes your IP address and technical request details to deliver the site, API '
        'and downloads securely and reliably. Hostinger provides the hosting. The application and '
        'reverse proxy do not keep general access logs. Technical error logs may contain connection '
        'and request data when a fault occurs. This data is processed to diagnose faults and maintain '
        'secure operation and is kept only as long as necessary for those purposes. The legal basis '
        'is Article 6(1)(f) GDPR.'
    )
    source = 'edition-description-en.html' if static else '/en/downloads'
    return (
        '<h2>Site access and hosting</h2><p>' + hosting + '</p>'
        '<h2>Cookies and browser storage</h2><p>This service uses no cookies and saves no '
        'preferences in browser storage. There is no web analytics or advertising. Access does '
        'not require an account.</p>'
        '<h2>Personal data in the catalogue</h2>'
        '<p>The catalogue draws on the preserved musiXplora export and other documented sources. '
        'It includes names, activities and biographical information for research into music and '
        'musical instruments. The legitimate interest in '
        'processing personal data lies in preserving and enabling scholarly reference to these '
        'sources under Article 6(1)(f) GDPR. The data is kept for its documented research purpose '
        'and reviewed for continued necessity and scope. The '
        f'<a href="{source}">data edition</a> describes the sources and coverage. '
        'To ask about a record, you can send its identifier to the address above.</p>'
        '<h2>Contact and external services</h2><p>If you email us, your address and message '
        'are processed to handle your enquiry and kept only as long as needed for that purpose or '
        'to meet legal requirements. The legal basis is Article 6(1)(f) GDPR, or Article 6(1)(b) '
        'GDPR for contract-related enquiries. When you follow an external link or retrieve an '
        'archive hosted elsewhere, the provider’s privacy information applies to that request.</p>'
        '<h2>Your rights</h2><p>Where the statutory conditions apply, you may request access, '
        'rectification, erasure, restriction of processing or data portability. Under Article 21 '
        'GDPR you may object to processing based on legitimate interests. You have the right to '
        'lodge a complaint with a data protection supervisory authority, such as the '
        '<a href="https://www.tlfdi.de/kontakt/">Thuringian Commissioner for Data Protection '
        'and Freedom of Information</a>.</p>'
    )


def export_static(directory):
    for lang in PATHS:
        other = "de" if lang == "en" else "en"
        for topic in TITLES[lang]:
            title, body = render(lang, topic, static=True)
            html = (
                f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width, initial-scale=1">'
                f'<title>{escape(title)} · openMusiXplora Portable</title>'
                '<link rel="stylesheet" href="catalogue.css"></head>'
                '<body><header class="mast"><div class="frame mast-inner">'
                '<a class="brand" href="index.html">openMusiXplora Portable</a>'
                f'<a class="language" href="{topic}-{other}.html" lang="{other}">'
                + ("Deutsch" if other == "de" else "English")
                + f'</a></div></header><main class="frame">{body}</main>'
                '<footer class="foot"><nav class="frame foot-inner">'
                + footer(lang, static=True) + '</nav></footer></body></html>'
            )
            (directory / f"{topic}-{lang}.html").write_text(html, encoding="utf-8")
