ST5 - EI

---------------------------------------------------------------

CARVALHO STABEN Joao Arthur

SENTEIO AFONSO Joao Pedro

---------------------------------------------------------------



**Question 1)**

Le système obéit aux informations provenant du « Gate ». Le « Gate » tient une file d'identifiants des trains et selon l'état de cette file, il peut envoyer « stop » ou « go ». 

Si la file est vide (len==0), le « Gate » reçoit « appr » et exécute la fonction *enqueue* pour ce train qui s'approche. S'il n'y a pas un « stop » reçu dans les 10 unités, le train atteint l'état « Cross » et traverse.

Si la file n'est pas vide (len>0), le « Gate » passe dans l'état « Occ » et, le « Gate » exécute la fonction enqueue et met le train qui s'approche à la fin de la file et, immédiatement, envoie « stop\[tail()] » pour faire ce train aller au « Stop ».

Quand la voie est dégagée (le train a traversé), le « Gate » execute la fonction *dequeue* puis verifie s'il reste quelqu'un. S'en reste, il fait le prochain train dans la file traverser. Sinon, il retourne à « Free » et attend autre « appr ». 



**Question 2)**

E<> forall (i : id\_t) Train(i).Cross = FAUX <--> E<> exists (i:id\_t) Train(i).Cross = VRAI

E<> exists (i : id\_t) ( Train(i).Cross \&\& forall (j : id\_t) (j != i imply Train(j).Stop)) = VRAI

A\[] not (forall (i : id\_t) forall (j : id\_t) (i != j \&\& Train(i).Cross \&\& Train(j).Cross)) = VRAI



Les proprietés sont verifiées. Ce n'est pas possible utiliser le « E<> forall », parce que, dans ce cas, cela voudrait dire : « il existe un scénario où tous les trains finissent en même temps dans « Cross » ». Alors, il faut utiliser « E<> exists ». 



**Question 3.1)**

Quelques résultats changent, plus spécifiquement la propriété « chaque fois qu'un train s'approche du pont, il finit par le traverser », qui sont devenus falses.  Quand un channel urgent est utilisé, il ne permet pas la passage du temps entre l'émission « go\[id]! » et la réception « go\[id] », mais quand il devient un channel commun, même si la synchronisation est prête c’est possible qui elle n'est pas réalisé et que le système attend indéfiniment. 

Dans le système, si le channel est urgent le train reçoit le signal instantanément quand le gate envoie le signal « go », mais si le channel n’est pas urgent c’est possible que le train attend indéfiniment dans l'état “Stop” et ne finisse pas par traverser.



**Question 3.2)**

Si l'état est modifié, ces proprietés ne marchent plus: 

*« There is never more than one train crossing the bridge (at any time instance). »*. 

Sans « committed », le « Gate » peut retarder l'envoi « stop » au train qui s'approche, rendant possible que deux trains traversent au même temps. 



*« Whenever a train approaches the bridge, it will eventually cross. ».* 

Sans « committed », ce n'est pas obligatoire que le « Gate » envoye « go » tout de suite. Alors, c'est possible qu'un train reste bloqué en « Stop » indéfiniment.



*« The system is deadlock-free. ».* Sans « committed », la transition n'est pas immédiate et alors, pendant « Gate » est dans l'état, il ne peut pas recevoir le commande « leave ». Donc, il peut y rester indéfiniment.



**Question 3.3)**

Si l'état est modifié, ces proprietés ne marchent plus:



**Question 4)**

Si l'état est modifié, ces proprietés ne marchent plus:







