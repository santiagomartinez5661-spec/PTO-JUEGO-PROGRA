from abc import ABC, abstractmethod
import os
import random
import shutil
import sys
import time

if os.name == "nt":
    import msvcrt
else:
    import select
    import termios
    import tty

FPS = 24


# =====================================================================
# 1. CÓDIGO DEL JUEGO
# =====================================================================
class Teclado:
    """Lee teclas sin esperar a que el usuario presione ENTER."""
    def __enter__(self):
        if os.name != "nt":
            self.fd = sys.stdin.fileno()
            self.config_original = termios.tcgetattr(self.fd)
            tty.setcbreak(self.fd)
        return self

    def __exit__(self, tipo, valor, traza):
        if os.name != "nt":
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.config_original)

    def leer(self):
        if os.name == "nt":
            return msvcrt.getwch().lower() if msvcrt.kbhit() else ""
        return sys.stdin.read(1).lower() if select.select([sys.stdin], [], [], 0)[0] else ""


class Entidad:
    def __init__(self, x, y):
        self.x, self.y, self.ancho = x, y, 1

    def dibujar(self):
        return "?"

    def colisiona_con(self, otra):
        return self.y == otra.y and self.x < otra.x + otra.ancho and otra.x < self.x + self.ancho


class Jugador(Entidad):
    def __init__(self, x, y):
        super().__init__(x, y)
        self.vidas, self.puntos = 3, 0
        self.ultimo_disparo = self.ultima_bomba = self.doble_hasta = 0

    def dibujar(self):
        return "pq" if time.monotonic() < self.doble_hasta else "A"


class Enemigo(Entidad):
    def __init__(self, x, y, vidas, puntos, delimitadores):
        super().__init__(x, y)
        self.ancho, self.vidas, self.puntos = 3, vidas, puntos
        self.delimitadores = delimitadores

    def dibujar(self):
        return f"{self.delimitadores[0]}{self.vidas}{self.delimitadores[1]}"

    def recibir_impacto(self, dano=1):
        self.vidas -= dano
        return self.vidas <= 0


class EnemigoBajo(Enemigo):
    def __init__(self, x, y):
        super().__init__(x, y, 1, 10, ("(", ")"))


class EnemigoMedio(Enemigo):
    def __init__(self, x, y):
        super().__init__(x, y, 2, 20, ("[", "]"))


class EnemigoDificil(Enemigo):
    def __init__(self, x, y):
        super().__init__(x, y, 4, 50, ("{", "}"))


class Disparo(Entidad):
    def __init__(self, x, y, direccion, doble=False):
        super().__init__(x, y)
        self.direccion, self.dano, self.doble = direccion, 1, doble
        self.ancho = 2 if doble else 1

    def mover(self):
        self.y += self.direccion

    def dibujar(self):
        return ("||" if self.doble else "|") if self.direccion < 0 else ("!!" if self.doble else "!")


class Bomba(Disparo):
    def __init__(self, x, y, direccion):
        super().__init__(x, y, direccion)
        self.dano = 2

    def dibujar(self):
        return "o"


class Escudo(Entidad):
    FORMA = ("  #####  ", " ####### ", "#########", "###   ###")
    ESTADOS = ("#", "-", "¨")

    def __init__(self, x, y):
        super().__init__(x, y)
        self.piezas = {
            (dx, dy): 0
            for dy, fila in enumerate(self.FORMA)
            for dx, caracter in enumerate(fila) if caracter != " "
        }

    def dibujar(self):
        return [
            "".join(" " if caracter == " " or (dx, dy) not in self.piezas
                   else self.ESTADOS[self.piezas[(dx, dy)]]
                   for dx, caracter in enumerate(fila))
            for dy, fila in enumerate(self.FORMA)
        ]

    def recibir_disparo(self, x, y):
        posicion = (x - self.x, y - self.y)
        if posicion not in self.piezas:
            return False
        self.piezas[posicion] += 1
        if self.piezas[posicion] >= 3:
            del self.piezas[posicion]
        return True

    def contiene_pieza(self, x, y):
        return (x - self.x, y - self.y) in self.piezas


# =====================================================================
# 2. POWER-UPS
# + = vida extra. D = nave y disparos dobles durante 8 segundos.
# =====================================================================
class PowerUp(Entidad):
    def __init__(self, x, y, tipo):
        super().__init__(x, y)
        self.tipo, self.ultimo_movimiento = tipo, time.monotonic()

    def dibujar(self):
        return self.tipo

    def mover(self):
        ahora = time.monotonic()
        if ahora - self.ultimo_movimiento >= 0.35:
            self.y += 1
            self.ultimo_movimiento = ahora


class SpaceInvaders:
    def __init__(self):
        columnas, filas = shutil.get_terminal_size(fallback=(100, 35))
        self.columnas_terminal = columnas
        self.ancho = max(45, min(columnas - 4, int((columnas - 4) * 0.85)))
        self.alto = max(14, min(filas - 6, int((filas - 6) * 0.62)))
        self.margen_superior = max(0, (filas - self.alto - 6) // 2)
        self.y_jugador = self.alto - 2
        self.y_escudos = min(int(self.alto * 0.68), self.y_jugador - len(Escudo.FORMA) - 2)
        self.jugador = Jugador(self.ancho // 2, self.y_jugador)

        ancho_escudo = len(Escudo.FORMA[0])
        separacion = (self.ancho - 3 * ancho_escudo) / 4
        posiciones = [round(separacion * (i + 1) + ancho_escudo * i) for i in range(3)]
        self.escudos = [Escudo(x, self.y_escudos) for x in posiciones]

        separacion = max(5, min(9, self.ancho // 13))
        inicio = (self.ancho - (7 * separacion + 3)) // 2
        tipos = (EnemigoDificil, EnemigoMedio, EnemigoBajo)
        self.enemigos = [tipos[fila](inicio + columna * separacion, fila * 2)
                         for fila in range(3) for columna in range(8)]

        self.disparos_jugador, self.bombas_jugador, self.disparos_enemigos = [], [], []
        self.powerups = []
        self.direccion_enemigos = 1
        self.ultimo_movimiento_enemigos = time.monotonic()
        self.intervalo_enemigos = 0.20
        self.proximo_disparo_enemigo = time.monotonic() + 1.5
        self.resultado = "GAME OVER"
        self.estetica = MotorEstetico()

    def dibujar(self):
        self.estetica.renderizar(self)

    def mover_jugador(self, accion):
        if accion in ("a", "d"):
            cambio = -2 if accion == "a" else 2
            self.jugador.x = max(0, min(self.ancho - self.jugador.ancho, self.jugador.x + cambio))
        elif accion == " ":
            ahora = time.monotonic()
            if ahora - self.jugador.ultimo_disparo >= 0.25:
                doble = ahora < self.jugador.doble_hasta
                self.disparos_jugador.append(Disparo(self.jugador.x, self.jugador.y - 1, -1, doble))
                self.jugador.ultimo_disparo = ahora
        elif accion == "b":
            ahora = time.monotonic()
            if ahora - self.jugador.ultima_bomba >= 1.0:
                self.bombas_jugador.append(Bomba(self.jugador.x, self.jugador.y - 1, -1))
                self.jugador.ultima_bomba = ahora

    def mover_enemigos(self):
        if not self.enemigos:
            return
        toca_borde = any(e.x + self.direccion_enemigos < 0 or
                         e.x + self.direccion_enemigos + e.ancho > self.ancho for e in self.enemigos)
        if toca_borde:
            self.direccion_enemigos *= -1
        for enemigo in self.enemigos:
            if toca_borde:
                enemigo.y += 1
            else:
                enemigo.x += self.direccion_enemigos
        self.eliminar_escudos_tocados_por_enemigos()

    def eliminar_escudos_tocados_por_enemigos(self):
        self.escudos = [
            escudo for escudo in self.escudos
            if not any(escudo.contiene_pieza(e.x + dx, e.y)
                       for e in self.enemigos for dx in range(e.ancho))
        ]

    def impacto_escudo(self, disparo):
        for escudo in self.escudos:
            if escudo.recibir_disparo(disparo.x, disparo.y):
                if not escudo.piezas:
                    self.escudos.remove(escudo)
                return True
        return False

    def actualizar_disparos_jugador(self):
        proyectiles = self.disparos_jugador[:] + self.bombas_jugador[:]
        for disparo in proyectiles:
            lista = self.bombas_jugador if isinstance(disparo, Bomba) else self.disparos_jugador
            disparo.mover()
            if disparo.y < 0:
                lista.remove(disparo)
                continue
            if self.impacto_escudo(disparo):
                lista.remove(disparo)
                continue

            objetivo = next((e for e in self.enemigos if disparo.colisiona_con(e)), None)
            if objetivo:
                eliminado = objetivo.recibir_impacto(disparo.dano)
                lista.remove(disparo)
                if eliminado:
                    self.enemigos.remove(objetivo)
                    self.jugador.puntos += objetivo.puntos
                    self.estetica.explotar(objetivo)
                    if random.random() < 0.25:
                        tipo = random.choice(("+", "D"))
                        self.powerups.append(PowerUp(objetivo.x + 1, objetivo.y, tipo))

    def actualizar_disparos_enemigos(self):
        for disparo in self.disparos_enemigos[:]:
            disparo.mover()
            if self.impacto_escudo(disparo):
                self.disparos_enemigos.remove(disparo)
            elif disparo.colisiona_con(self.jugador):
                self.disparos_enemigos.remove(disparo)
                self.jugador.vidas -= 1
            elif disparo.y >= self.alto:
                self.disparos_enemigos.remove(disparo)

    def actualizar_powerups(self):
        ahora = time.monotonic()
        if self.jugador.ancho == 2 and ahora >= self.jugador.doble_hasta:
            self.jugador.ancho = 1
        for powerup in self.powerups[:]:
            powerup.mover()
            if powerup.y >= self.jugador.y - 2 and abs(powerup.x - self.jugador.x) <= 2:
                if powerup.tipo == "+":
                    self.jugador.vidas = min(5, self.jugador.vidas + 1)
                else:
                    self.jugador.doble_hasta = ahora + 8
                    self.jugador.ancho = 2
                    self.jugador.x = min(self.jugador.x, self.ancho - 2)
                self.powerups.remove(powerup)
            elif powerup.y > self.jugador.y:
                self.powerups.remove(powerup)

    def jugar(self, teclado):
        print("\033[?25l\033[2J\033[H", end="")
        try:
            while self.jugador.vidas > 0 and self.enemigos:
                inicio = time.monotonic()
                accion = teclado.leer()
                if accion == "q":
                    self.resultado = "PARTIDA TERMINADA"
                    break

                self.mover_jugador(accion)
                self.actualizar_disparos_jugador()
                ahora = time.monotonic()
                if self.enemigos and ahora >= self.proximo_disparo_enemigo:
                    tirador = random.choice(self.enemigos)
                    self.disparos_enemigos.append(Disparo(tirador.x + 1, tirador.y + 1, 1))
                    intervalo = (random.uniform(0.7, 1.2) if isinstance(tirador, EnemigoDificil)
                                 else random.uniform(1.5, 2.5))
                    self.proximo_disparo_enemigo = ahora + intervalo

                self.actualizar_disparos_enemigos()
                self.actualizar_powerups()
                if ahora - self.ultimo_movimiento_enemigos >= self.intervalo_enemigos:
                    self.mover_enemigos()
                    self.ultimo_movimiento_enemigos = ahora
                if any(e.y >= self.jugador.y - 1 for e in self.enemigos):
                    self.jugador.vidas = 0

                self.dibujar()
                time.sleep(max(0, 1 / FPS - (time.monotonic() - inicio)))

            print("\033[2J\033[H", end="")
            self.dibujar()
            if not self.enemigos:
                self.resultado = "GANASTE"
            elif self.jugador.vidas <= 0:
                self.resultado = "GAME OVER"
            print("\n" + self.resultado)
            print(f"Puntaje final: {self.jugador.puntos}")
            print("FIN DEL PROTOTIPO")
        finally:
            print("\033[?25h", end="")


# =====================================================================
# 3. APORTE VISUAL: NEON + LAMBDA + STRATEGY + FACTORY + SINGLETON
# =====================================================================
crear_pintor = lambda cod: (lambda txt: f"\033[{cod}m{txt}\033[0m")


class EstrategiaTema(ABC):
    @abstractmethod
    def paleta(self):
        pass

    @abstractmethod
    def bordes(self):
        pass


class TemaNeon(EstrategiaTema):
    nombre = "NEON"

    def bordes(self):
        return ("╔", "═", "╗", "║", "╚", "╝")

    def paleta(self):
        codigos = {
            "Jugador": "1;95", "EnemigoBajo": "96", "EnemigoMedio": "94",
            "EnemigoDificil": "1;93", "Bomba": "1;91", "Disparo": "1;91",
            "PowerUp": "1;92", "DisparoEne": "1;91", "Explosion": "1;95",
            "Borde": "95", "#": "1;93", "-": "1;93", "¨": "1;93"
        }
        return {nombre: crear_pintor(codigo) for nombre, codigo in codigos.items()}


class FabricaExplosiones:
    @staticmethod
    def crear(x, y, es_dificil=False):
        return [[x + random.randint(-1, 2), y + random.randint(-1, 1),
                 random.choice(("*", "+", "·")), 3]
                for _ in range(5 if es_dificil else 2)]


class MotorEstetico:
    _instancia = None

    def __new__(cls):
        if cls._instancia is None:
            cls._instancia = super().__new__(cls)
            os.system("")
            cls._instancia.tema = TemaNeon()
            cls._instancia.particulas = []
        return cls._instancia

    def explotar(self, enemigo):
        self.particulas.extend(FabricaExplosiones.crear(
            enemigo.x, enemigo.y, isinstance(enemigo, EnemigoDificil)))

    def renderizar(self, juego):
        tema, col = self.tema, self.tema.paleta()
        esq_si, horiz, esq_sd, vert, esq_ii, esq_id = tema.bordes()
        for particula in self.particulas:
            particula[3] -= 1
        self.particulas = list(filter(lambda p: p[3] > 0, self.particulas))

        tablero = [[(" ", None) for _ in range(juego.ancho)] for _ in range(juego.alto)]
        objetos = ([juego.jugador] + juego.enemigos + juego.escudos + juego.disparos_jugador
                   + juego.bombas_jugador + juego.disparos_enemigos + juego.powerups)
        for obj in objetos:
            if not (0 <= obj.x < juego.ancho and 0 <= obj.y < juego.alto):
                continue
            rep = obj.dibujar()
            clave = ("DisparoEne" if isinstance(obj, Disparo) and not isinstance(obj, Bomba)
                     and obj.direccion > 0 else type(obj).__name__)
            filas = (rep,) if isinstance(rep, str) else rep
            for dy, fila in enumerate(filas):
                if not 0 <= obj.y + dy < juego.alto:
                    continue
                for dx, caracter in enumerate(fila):
                    if caracter != " " and 0 <= obj.x + dx < juego.ancho:
                        color = col.get(clave) if isinstance(rep, str) else col.get(caracter)
                        tablero[obj.y + dy][obj.x + dx] = (caracter, color)

        for x, y, simbolo, _ in filter(
                lambda p: 0 <= p[0] < juego.ancho and 0 <= p[1] < juego.alto, self.particulas):
            tablero[y][x] = (simbolo, col["Explosion"])

        centro = juego.columnas_terminal - 1
        pad = " " * max(0, (centro - (juego.ancho + 2)) // 2)
        print("\033[H" + "\n" * juego.margen_superior, end="")
        print(col["Jugador"](f"SPACE INVADERS [{tema.nombre}]".center(centro)))
        print(f"Puntos: {juego.jugador.puntos}   Vidas: {juego.jugador.vidas}".center(centro))
        print(pad + col["Borde"](esq_si + horiz * juego.ancho + esq_sd))
        for fila in tablero:
            celdas = map(lambda c: c[1](c[0]) if c[1] else c[0], fila)
            print(f"{pad}{col['Borde'](vert)}{''.join(celdas)}{col['Borde'](vert)}")
        print(pad + col["Borde"](esq_ii + horiz * juego.ancho + esq_id))
        print("Controles: A = izq | D = der".center(centro))
        print("ESPACIO = misil | B = bomba | Q = salir".center(centro))
        print("Enemigos: (1) facil | [2] medio | {4} dificil".center(centro))
        print("Power-ups: + vida extra | D nave y disparos dobles (8s)".center(centro))
        sys.stdout.flush()


def main():
    print("SPACE INVADERS")
    print("Presiona 1 para iniciar o 2 para salir.")
    with Teclado() as teclado:
        while True:
            tecla = teclado.leer()
            if tecla == "1":
                SpaceInvaders().jugar(teclado)
                break
            if tecla in ("2", "q"):
                print("Fin del prototipo.")
                break
            time.sleep(0.03)


# =====================================================================
# 4. SEGUNDO NIVEL: ENEMIGOS MAS RESISTENTES Y TEMA DARK ROJO
# Este bloque se agrega sin modificar las clases y funciones anteriores.
# =====================================================================
class EnemigoEspecial(ABC):
    @abstractmethod
    def intervalo_disparo(self):
        pass


class EnemigoRapido(Enemigo, EnemigoEspecial):
    vidas, puntos, delimitadores = 0, 0, ("[", "]")

    def __init__(self, x, y):
        super().__init__(x, y, self.vidas, self.puntos, self.delimitadores)

    def intervalo_disparo(self):
        return random.uniform(0.15, 0.30)


class EnemigoCinco(EnemigoRapido):
    vidas, puntos = 5, 60


class EnemigoSiete(EnemigoRapido):
    vidas, puntos, delimitadores = 7, 80, ("{", "}")


class TemaRojoOscuro(EstrategiaTema):
    nombre = "DARK RED"

    def bordes(self):
        return ("╔", "═", "╗", "║", "╚", "╝")

    def paleta(self):
        colores = {
            "Jugador": lambda t: crear_pintor("38;5;208" if t.startswith("SPACE INVADERS") else "1;95")(t),
            "EnemigoDificil": "1;91;40", "EnemigoCinco": "1;31;40",
            "EnemigoSiete": "1;91;40", "Bomba": "1;91;40",
            "Disparo": "1;93;40", "PowerUp": "1;97;40",
            "DisparoEne": "1;91;40", "Explosion": "1;91;40",
            "Borde": "1;31;40", "#": "31;40", "-": "1;31;40", "¨": "1;91;40"
        }
        return {k: v if callable(v) else crear_pintor(v) for k, v in colores.items()}


def crear_oleada_nivel2(juego):
    separacion = max(5, min(9, juego.ancho // 13))
    inicio = (juego.ancho - (7 * separacion + 3)) // 2
    # De atrás hacia adelante: 7, 5 y 4 vidas.
    tipos = (EnemigoSiete, EnemigoCinco, EnemigoDificil)
    juego.enemigos = [tipos[f](inicio + c * separacion, f * 2)
                      for f in range(3) for c in range(8)]


def preparar_nivel2(juego):
    ancho = len(Escudo.FORMA[0])
    separacion = (juego.ancho - 3 * ancho) / 4
    juego.escudos = [Escudo(round(separacion * (i + 1) + ancho * i), juego.y_escudos)
                     for i in range(3)]
    juego.disparos_jugador.clear()
    juego.bombas_jugador.clear()
    juego.disparos_enemigos.clear()
    juego.powerups.clear()
    juego.direccion_enemigos = 1
    juego.intervalo_enemigos = 0.20
    juego.ultimo_movimiento_enemigos = time.monotonic()
    juego.proximo_disparo_enemigo = time.monotonic() + 1.5
    juego.jugador.vidas = min(5, juego.jugador.vidas + 1)
    crear_oleada_nivel2(juego)


def intervalo_disparo_nivel(tirador, nivel):
    if nivel == 2:
        return (tirador.intervalo_disparo() if isinstance(tirador, EnemigoEspecial)
                else random.uniform(0.30, 0.50))
    return random.uniform(0.70, 1.20) if isinstance(tirador, EnemigoDificil) else random.uniform(1.50, 2.50)


# En DARK RED, solo los enemigos de 5 vidas garantizan un power-up.
_actualizar_disparos_jugador_original = SpaceInvaders.actualizar_disparos_jugador


def actualizar_disparos_nivel2(self):
    if self.nivel != 2:
        return _actualizar_disparos_jugador_original(self)
    for disparo in self.disparos_jugador[:] + self.bombas_jugador[:]:
        lista = self.bombas_jugador if isinstance(disparo, Bomba) else self.disparos_jugador
        disparo.mover()
        if disparo.y < 0 or self.impacto_escudo(disparo):
            lista.remove(disparo)
            continue
        enemigo = next((e for e in self.enemigos if disparo.colisiona_con(e)), None)
        if enemigo:
            eliminado = enemigo.recibir_impacto(disparo.dano)
            lista.remove(disparo)
            if eliminado:
                self.enemigos.remove(enemigo)
                self.jugador.puntos += enemigo.puntos
                self.estetica.explotar(enemigo)
                if random.random() < (1.0 if isinstance(enemigo, EnemigoCinco) else 0.25):
                    self.powerups.append(PowerUp(enemigo.x + 1, enemigo.y, random.choice(("+", "D"))))


SpaceInvaders.actualizar_disparos_jugador = actualizar_disparos_nivel2


# Añade el número de nivel sin reemplazar el renderizado original.
_renderizar_anterior = MotorEstetico.renderizar


def renderizar_con_nivel(self, juego):
    _renderizar_anterior(self, juego)
    print(f"NIVEL: {getattr(juego, 'nivel', 1)}".center(juego.columnas_terminal - 1))
    sys.stdout.flush()


MotorEstetico.renderizar = renderizar_con_nivel


def jugar_dos_niveles(self, teclado):
    self.estetica.tema, self.nivel, self.resultado = TemaNeon(), 1, "GAME OVER"
    self.estetica.particulas.clear()
    print("\033[?25l\033[2J\033[H", end="")
    try:
        while self.nivel <= 2 and self.jugador.vidas > 0:
            while self.jugador.vidas > 0 and self.enemigos:
                inicio = time.monotonic()
                accion = teclado.leer()
                if accion == "q":
                    self.resultado = "PARTIDA TERMINADA"
                    break
                self.mover_jugador(accion)
                self.actualizar_disparos_jugador()
                ahora = time.monotonic()
                if ahora >= self.proximo_disparo_enemigo and self.enemigos:
                    tirador = random.choice(self.enemigos)
                    self.disparos_enemigos.append(Disparo(tirador.x + 1, tirador.y + 1, 1))
                    self.proximo_disparo_enemigo = ahora + intervalo_disparo_nivel(tirador, self.nivel)
                self.actualizar_disparos_enemigos()
                self.actualizar_powerups()
                if ahora - self.ultimo_movimiento_enemigos >= self.intervalo_enemigos:
                    self.mover_enemigos()
                    self.ultimo_movimiento_enemigos = ahora
                if any(e.y >= self.jugador.y - 1 for e in self.enemigos):
                    self.jugador.vidas = 0
                self.dibujar()
                time.sleep(max(0, 1 / FPS - (time.monotonic() - inicio)))

            if self.resultado == "PARTIDA TERMINADA" or self.jugador.vidas <= 0:
                break
            self.jugador.puntos += 100
            if self.nivel == 1:
                self.nivel = 2
                self.estetica.tema = TemaRojoOscuro()
                preparar_nivel2(self)
                print("\033[2J\033[H", end="")
                print("¡OLEADA COMPLETADA!".center(self.columnas_terminal - 1))
                print("BONO: 100 PUNTOS".center(self.columnas_terminal - 1))
                print("NIVEL 2 - DARK RED".center(self.columnas_terminal - 1))
                time.sleep(2)
            else:
                self.resultado = "GANASTE"
                break

        print("\033[2J\033[H", end="")
        self.dibujar()
        if self.resultado == "PARTIDA TERMINADA":
            print("\nPARTIDA TERMINADA")
        elif self.jugador.vidas <= 0:
            self.resultado = "GAME OVER"
            print("\nDERROTA")
        else:
            print("\nGANASTE")
        print(f"Puntaje final: {self.jugador.puntos}")
        print("FIN DEL PROTOTIPO")
    finally:
        print("\033[?25h", end="")


SpaceInvaders.jugar = jugar_dos_niveles


def main():
    with Teclado() as teclado:
        while True:
            print("\033[2J\033[H", end="")
            print("SPACE INVADERS\n1. Iniciar partida\n2. Salir")
            tecla = ""
            while tecla not in ("1", "2", "q"):
                tecla = teclado.leer()
                time.sleep(0.03)
            if tecla in ("2", "q"):
                print("Fin del prototipo.")
                break
            SpaceInvaders().jugar(teclado)
            print("\nPresiona cualquier tecla para regresar al menu.")
            while not teclado.leer():
                time.sleep(0.03)

if __name__ == "__main__":
    main()