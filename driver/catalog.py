"""Validate commands before contacting the robot. Swift and the form share the schemas."""
import re
if __package__:
    from . import advanced, cleaning, equipment, map_settings
    from .connection import PublicError
else:
    import advanced, cleaning, equipment, map_settings
    from connection import PublicError

MODULES = (advanced, cleaning, equipment, map_settings)
HANDLERS = {name: m for m in MODULES for name in m.SPECS}
if len(HANDLERS) != sum(len(m.SPECS) for m in MODULES):
    raise ValueError("Повтор команды в разных модулях")
SPECS = {name: module.SPECS[name] for name, module in HANDLERS.items()}


def valid(spec, writing, args):
    if not spec or spec["write"] is not writing or type(args) is not dict:
        return False
    fields = spec.get("fields", {})
    if fields.keys() != args.keys():
        return False
    for key, value in args.items():
        field = fields[key]
        if field[1] == "text":
            if (type(value) is not str or value != value.strip() or not 1 <= len(value) <= field[2]
                    or not re.fullmatch(r"[a-zA-Z0-9 -]+", value)):
                return False
            continue
        if type(value) is not int:
            return False
        if len(field) == 2:
            if str(value) not in field[1]:
                return False
        elif not field[1] <= value <= field[2]:
            return False
    return True


async def run(driver, v1, writing, name, args, *, cloud):
    spec = SPECS.get(name) if type(name) is str else None
    if not valid(spec, writing, args):
        raise PublicError("Команда или её параметры недопустимы.")
    if spec.get("cloud") and driver.device.direct:
        raise PublicError("При подключении по IP этот запрос недоступен.")
    if spec.get("cloud") == "write" and not cloud:
        raise PublicError("Откройте «Доступ» и разрешите управление вне дома.")
    if spec.get("local"):
        if not driver.device.is_local_connected:
            raise PublicError("Для этого действия нужна прямая связь по Wi-Fi.")
        cloud = False
    result = await HANDLERS[name].execute(driver, v1, name, args, cloud=cloud)
    # A separate container prevents requests from overriding authentication or protocol fields.
    if (type(result) is not dict or len(result) > 128 or
            any(type(k) is not str or len(k) > 128 or type(v) not in (str, int)
                or len(str(v)) > 512 for k, v in result.items())):
        raise PublicError("Не удалось разобрать результат. Проверьте состояние робота.")
    return {"details": result}
