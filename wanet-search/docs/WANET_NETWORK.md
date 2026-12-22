# Réseau WanetLink

Le navigateur s’appuie sur le DNS remis par le réseau. `wanet_dns.py` suit
l’interface configurée et fournit les zones privées Wanet.

La découverte sonde le DNS configuré puis des URLs HTTPS connues avec validation
TLS. Elle n’invente pas de gateway et ne réécrit pas les réponses DNS. Pour
l’accès sans Internet mondial, le routeur doit distribuer par DHCP l’adresse
courante du DNS WanetLink; cette tâche relève de l’infrastructure réseau.

L’état hors réseau Wanet présente « WanetLink n’est pas disponible », avec
Réessayer et Diagnostic réseau. Aucun détail serveur ou stack trace dans l’écran.

