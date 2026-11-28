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

FPS = 15


# =====================================================================
# 1. CÓDIGO ORIGINAL DE TUS COMPAÑEROS (INTACTO)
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
            if msvcrt.kbhit():
                return msvcrt.getwch().lower()
        else:
            disponible = select.select([sys.stdin], [], [], 0)[0]
            if disponible:
                return sys.stdin.read(1).lower()
        return ""


class Entidad:
    def __init__(self, x, y):
        self.x = x
        self.y = y
        self.ancho = 1

    def dibujar(self):
        return "?"

    def colisiona_con(self, otra):
        return (self.y == otra.y and self.x < otra.x + otra.ancho and otra.x < self.x + self.ancho)


class Jugador(Entidad):
    def __init__(self, x, y):
        super().__init__(x, y)
        self.vidas = 3
        self.puntos = 0
        self.ultimo_disparo = 0
        self.ultima_bomba = 0

    def dibujar(self):
        return "A"


class Enemigo(Entidad):
    def __init__(self, x, y, vidas, puntos, delimitadores):
        super().__init__(x, y)
        self.ancho = 3
        self.vidas = vidas
        self.puntos = puntos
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


class EnemigoJefe(Enemigo):
    def __init__(self, x, y):
        super().__init__(x, y, 3, 50, ("{", "}"))


class Disparo(Entidad):
    def __init__(self, x, y, direccion):
        super().__init__(x, y)
        self.direccion = direccion
        self.dano = 1

    def mover(self):
        self.y += self.direccion

    def dibujar(self):
        if self.direccion < 0:
            return "|"
        return "!"


class Bomba(Disparo):
    def __init__(self, x, y, direccion):
        super().__init__(x, y, direccion)
        self.dano = 2

    def dibujar(self):
        return "o"


class Escudo(Entidad):
    FORMA = (
        "  #####  ",
        " ####### ",
        "#########",
        "###   ###",
    )

    def __init__(self, x, y):
        super().__init__(x, y)
        self.piezas = {}
        for dy, fila in enumerate(self.FORMA):
            for dx, caracter in enumerate(fila):
                if caracter != " ":
                    self.piezas[(dx, dy)] = 0

    def dibujar(self):
        filas_dibujadas = []
        for dy, fila in enumerate(self.FORMA):
            fila_dibujada = ""
            for dx, caracter in enumerate(fila):
                posicion = (dx, dy)
                if caracter == " ":
                    fila_dibujada += " "
                elif posicion not in self.piezas:
                    fila_dibujada += " "
                else:
                    impactos = self.piezas[posicion]
                    estados = ("#", "-", "¨")
                    fila_dibujada += estados[impactos]
            filas_dibujadas.append(fila_dibujada)
        return filas_dibujadas

    def recibir_disparo(self, x, y):
        posicion = (x - self.x, y - self.y)
        if posicion not in self.piezas:
            return False

        self.piezas[posicion] += 1
        if self.piezas[posicion] >= 3:
            del self.piezas[posicion]
        return True

    def contiene_pieza(self, x, y):
        posicion = (x - self.x, y - self.y)
        return posicion in self.piezas


class SpaceInvaders:
    def __init__(self):
        columnas_terminal, filas_terminal = shutil.get_terminal_size(fallback=(100, 35))
        self.columnas_terminal = columnas_terminal
        self.ancho = max(45, min(columnas_terminal - 4, int((columnas_terminal - 4) * 0.85)))
        self.alto = max(14, min(filas_terminal - 6, int((filas_terminal - 6) * 0.62)))
        self.margen_superior = max(0, (filas_terminal - (self.alto + 6)) // 2)
        self.y_jugador = self.alto - 2
        self.y_escudos = min(int(self.alto * 0.68), self.y_jugador - len(Escudo.FORMA) - 2)
        self.jugador = Jugador(self.ancho // 2, self.y_jugador)
        ancho_escudo = len(Escudo.FORMA[0])
        separacion_escudos = (self.ancho - 4 * ancho_escudo) / 5
        posiciones_escudos = [round(separacion_escudos * (i + 1) + ancho_escudo * i) for i in range(4)]
        self.escudos = [Escudo(x, self.y_escudos) for x in posiciones_escudos]
        separacion_enemigos = max(5, min(9, self.ancho // 13))
        ancho_formacion = 7 * separacion_enemigos + 3
        inicio_enemigos = (self.ancho - ancho_formacion) // 2
        tipos_enemigos = (EnemigoJefe, EnemigoMedio, EnemigoBajo)
        self.enemigos = [
            tipos_enemigos[fila](inicio_enemigos + columna * separacion_enemigos, 2 + fila * 2)
            for fila in range(3)
            for columna in range(8)
        ]
        self.disparos_jugador = []
        self.bombas_jugador = []
        self.disparos_enemigos = []
        self.direccion_enemigos = 1
        self.ultimo_movimiento_enemigos = time.monotonic()
        self.intervalo_enemigos = 0.20
        self.proximo_disparo_enemigo = time.monotonic() + 1.5
        self.resultado = "GAME OVER"
        self.estetica = MotorEstetico()

    def dibujar(self):
        self.estetica.renderizar(self)

    def mover_jugador(self, accion):
        if accion == "a":
            self.jugador.x = max(0, self.jugador.x - 2)
        elif accion == "d":
            self.jugador.x = min(self.ancho - 1, self.jugador.x + 2)
        elif accion == " ":
            ahora = time.monotonic()
            if ahora - self.jugador.ultimo_disparo >= 0.25:
                self.disparos_jugador.append(
                    Disparo(self.jugador.x, self.jugador.y - 1, -1)
                )
                self.jugador.ultimo_disparo = ahora
        elif accion == "b":
            ahora = time.monotonic()
            if ahora - self.jugador.ultima_bomba >= 1.0:
                self.bombas_jugador.append(
                    Bomba(self.jugador.x, self.jugador.y - 1, -1)
                )
                self.jugador.ultima_bomba = ahora
        elif accion == "t":
            self.estetica.cambiar_tema()

    def mover_enemigos(self):
        if not self.enemigos:
            return

        toca_borde = any(
            enemigo.x + self.direccion_enemigos < 0
            or enemigo.x + self.direccion_enemigos + enemigo.ancho > self.ancho
            for enemigo in self.enemigos
        )

        if toca_borde:
            self.direccion_enemigos *= -1
            for enemigo in self.enemigos:
                enemigo.y += 1
        else:
            for enemigo in self.enemigos:
                enemigo.x += self.direccion_enemigos

        self.eliminar_escudos_tocados_por_enemigos()

    def eliminar_escudos_tocados_por_enemigos(self):
        for enemigo in self.enemigos:
            for escudo in self.escudos[:]:
                if any(escudo.contiene_pieza(enemigo.x + desplazamiento, enemigo.y)
                       for desplazamiento in range(enemigo.ancho)):
                    self.escudos.remove(escudo)

    def actualizar_disparos_jugador(self):
        proyectiles = self.disparos_jugador[:] + self.bombas_jugador[:]
        for disparo in proyectiles:
            lista_proyectiles = self.bombas_jugador if isinstance(disparo, Bomba) else self.disparos_jugador
            disparo.mover()

            if disparo.y < 0:
                lista_proyectiles.remove(disparo)
                continue

            escudo_golpeado = None
            for escudo in self.escudos:
                if escudo.recibir_disparo(disparo.x, disparo.y):
                    escudo_golpeado = escudo
                    break

            if escudo_golpeado is not None:
                lista_proyectiles.remove(disparo)
                if not escudo_golpeado.piezas:
                    self.escudos.remove(escudo_golpeado)
                continue

            objetivo = None
            for enemigo in self.enemigos:
                if disparo.colisiona_con(enemigo):
                    objetivo = enemigo
                    break

            if objetivo is not None:
                eliminado = objetivo.recibir_impacto(disparo.dano)
                lista_proyectiles.remove(disparo)
                if eliminado:
                    self.enemigos.remove(objetivo)
                    self.jugador.puntos += objetivo.puntos
                    self.estetica.explotar(objetivo)

    def actualizar_disparos_enemigos(self):
        for disparo in self.disparos_enemigos[:]:
            disparo.mover()

            escudo_golpeado = None
            for escudo in self.escudos:
                if escudo.recibir_disparo(disparo.x, disparo.y):
                    escudo_golpeado = escudo
                    break

            if escudo_golpeado is not None:
                self.disparos_enemigos.remove(disparo)
                if not escudo_golpeado.piezas:
                    self.escudos.remove(escudo_golpeado)
                continue

            if disparo.colisiona_con(self.jugador):
                self.disparos_enemigos.remove(disparo)
                self.jugador.vidas -= 1
            elif disparo.y >= self.alto:
                self.disparos_enemigos.remove(disparo)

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
                    self.disparos_enemigos.append(
                        Disparo(tirador.x + 1, tirador.y + 1, 1)
                    )
                    self.proximo_disparo_enemigo = ahora + random.uniform(1.5, 2.5)

                self.actualizar_disparos_enemigos()

                if ahora - self.ultimo_movimiento_enemigos >= self.intervalo_enemigos:
                    self.mover_enemigos()
                    self.ultimo_movimiento_enemigos = ahora

                if any(enemigo.y >= self.jugador.y - 1 for enemigo in self.enemigos):
                    self.jugador.vidas = 0

                self.dibujar()
                tiempo_usado = time.monotonic() - inicio
                time.sleep(max(0, 1 / FPS - tiempo_usado))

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
# 2. TU APORTE VISUAL AL FINAL: LAMBDA + STRATEGY + FACTORY + SINGLETON
# =====================================================================
crear_pintor = lambda cod: (lambda txt: f"\033[{cod}m{txt}\033[0m")


class EstrategiaTema(ABC):
    @abstractmethod
    def paleta(self): pass
    @abstractmethod
    def bordes(self): pass


class TemaArcade(EstrategiaTema):
    nombre = "ARCADE"
    def bordes(self): return ("+", "-", "+", "|", "+", "+")
    def paleta(self):
        return {
            "Jugador": crear_pintor("1;96"), "EnemigoBajo": crear_pintor("92"),
            "EnemigoMedio": crear_pintor("93"), "EnemigoJefe": crear_pintor("1;91"),
            "Bomba": crear_pintor("1;95"), "Disparo": crear_pintor("1;97"),
            "DisparoEne": crear_pintor("91"), "Explosion": crear_pintor("1;93"),
            "Borde": crear_pintor("94"), "#": crear_pintor("92"),
            "-": crear_pintor("93"), "¨": crear_pintor("91"),
        }


class TemaNeon(EstrategiaTema):
    nombre = "NEON"
    def bordes(self): return ("╔", "═", "╗", "║", "╚", "╝")
    def paleta(self):
        return {
            "Jugador": crear_pintor("1;95"), "EnemigoBajo": crear_pintor("96"),
            "EnemigoMedio": crear_pintor("94"), "EnemigoJefe": crear_pintor("1;93"),
            "Bomba": crear_pintor("1;91"), "Disparo": crear_pintor("1;96"),
            "DisparoEne": crear_pintor("95"), "Explosion": crear_pintor("1;95"),
            "Borde": crear_pintor("95"), "#": crear_pintor("96"),
            "-": crear_pintor("95"), "¨": crear_pintor("91"),
        }


class FabricaExplosiones:
    @staticmethod
    def crear(x, y, es_jefe=False):
        return [[x + random.randint(-1, 2), y + random.randint(-1, 1), random.choice(["*", "+", "·"]), 3]
                for _ in range(5 if es_jefe else 2)]


class MotorEstetico:
    _instancia = None
    def __new__(cls):
        if not cls._instancia:
            cls._instancia = super().__new__(cls)
            os.system("")
            cls._instancia.temas = [TemaArcade(), TemaNeon()]
            cls._instancia.idx = 0
            cls._instancia.particulas = []
        return cls._instancia

    def cambiar_tema(self):
        self.idx = (self.idx + 1) % len(self.temas)

    def explotar(self, enemigo):
        self.particulas.extend(FabricaExplosiones.crear(enemigo.x, enemigo.y, isinstance(enemigo, EnemigoJefe)))

    def renderizar(self, juego):
        tema = self.temas[self.idx]
        col = tema.paleta()
        esq_si, horiz, esq_sd, vert, esq_ii, esq_id = tema.bordes()

        for p in self.particulas: p[3] -= 1
        self.particulas = list(filter(lambda p: p[3] > 0, self.particulas))

        tablero = [[(" ", None) for _ in range(juego.ancho)] for _ in range(juego.alto)]
        objetos = [juego.jugador] + juego.enemigos + juego.escudos + juego.disparos_jugador + juego.bombas_jugador + juego.disparos_enemigos

        for obj in objetos:
            if 0 <= obj.x < juego.ancho and 0 <= obj.y < juego.alto:
                rep = obj.dibujar()
                clave = "DisparoEne" if isinstance(obj, Disparo) and not isinstance(obj, Bomba) and obj.direccion > 0 else type(obj).__name__
                if isinstance(rep, str):
                    for dx, ch in enumerate(rep):
                        if 0 <= obj.x + dx < juego.ancho:
                            tablero[obj.y][obj.x + dx] = (ch, col.get(clave))
                else:
                    for dy, fila in enumerate(rep):
                        for dx, ch in enumerate(fila):
                            if ch != " " and 0 <= obj.x + dx < juego.ancho and 0 <= obj.y + dy < juego.alto:
                                tablero[obj.y + dy][obj.x + dx] = (ch, col.get(ch))

        for x, y, sim, _ in filter(lambda p: 0 <= p[0] < juego.ancho and 0 <= p[1] < juego.alto, self.particulas):
            tablero[y][x] = (sim, col["Explosion"])

        print("\033[H" + "\n" * juego.margen_superior, end="")
        print(col["Jugador"](f"SPACE INVADERS [{tema.nombre}]".center(juego.columnas_terminal - 1)))
        print(f"Puntos: {juego.jugador.puntos}   Vidas: {juego.jugador.vidas}".center(juego.columnas_terminal - 1))

        pad = " " * max(0, (juego.columnas_terminal - 1 - (juego.ancho + 2)) // 2)
        print(pad + col["Borde"](esq_si + horiz * juego.ancho + esq_sd))
        for fila in tablero:
            celdas = map(lambda c: c[1](c[0]) if c[1] else c[0], fila)
            print(f"{pad}{col['Borde'](vert)}{''.join(celdas)}{col['Borde'](vert)}")
        print(pad + col["Borde"](esq_ii + horiz * juego.ancho + esq_id))
        print("Controles: A = izq | D = der | T = tema visual".center(juego.columnas_terminal - 1))
        print("ESPACIO = misil | B = bomba | Q = salir".center(juego.columnas_terminal - 1))
        print("Enemigos: (1) facil | [2] medio | {3} jefe".center(juego.columnas_terminal - 1))
        sys.stdout.flush()


def main():
    print("SPACE INVADERS")
    print("Presiona 1 para iniciar o 2 para salir.")
    with Teclado() as teclado:
        while True:
            tecla = teclado.leer()
            if tecla == "1":
                juego = SpaceInvaders()
                juego.jugar(teclado)
                break
            elif tecla == "2" or tecla == "q":
                print("Fin del prototipo.")
                break
            time.sleep(0.03)


if __name__ == "__main__":
    main()