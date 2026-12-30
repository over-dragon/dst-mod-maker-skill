"""Check the optional action skeleton with a stubbed mod environment, never a live mod."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from check_mod import lex, literal, simple_calls

ASSETS = Path(__file__).resolve().parents[1] / "assets"
LUA = next((exe for name in ("lua5.1", "lua", "luajit", "lua5.4", "lua5.3", "lua5.2")
            if (exe := shutil.which(name))), None)


def template(name):
    text = (ASSETS / (name + ".lua")).read_text(encoding="utf-8-sig")
    if name == "modmain":
        text = re.sub(r'^--\s*(modimport\("main/(?:language|actions|prefabs|stategraphs)"\))', r"\1", text, flags=re.M)
    elif name.startswith("main/string_"):
        text = re.sub(r"^--\s*(STRINGS\.ACTIONS\.MY_ACTION\s*=)", r"\1", text, flags=re.M)
    return text


HARNESS = r"""
local function simulate(locale, master)
    local handlers, loaded, candidate, hook = {}, {}, nil, nil
    local env = {GLOBAL = _G, ACTIONS = {}, STRINGS = {ACTIONS = {}},
                 LOC = {GetLocaleCode = function() return locale end}}
    env.env = env
    function env.modimport(name)
        assert(not loaded[name], "duplicate import: "..name)
        loaded[name] = true
        local chunk = assert(loadfile(name..".lua", "t", env))
        if setfenv then setfenv(chunk, env) end
        chunk()
    end
    function env.orderedPairs(t)
        local keys, i = {}, 0
        for k in pairs(t) do keys[#keys+1] = k end
        table.sort(keys)
        return function()
            i = i + 1
            return keys[i], t[keys[i]]
        end
    end
    function env.AddAction(id, label, fn)
        assert(id == "MY_ACTION" and not env.ACTIONS[id] and type(fn) == "function")
        assert(type(label) == "string" and label ~= "" and label == env.STRINGS.ACTIONS[id])
        env.ACTIONS[id] = {id = id, str = label, fn = fn}
        return env.ACTIONS[id]
    end
    function env.AddComponentAction(kind, component, fn)
        assert(env.ACTIONS.MY_ACTION and not candidate and type(fn) == "function")
        assert(kind == "SCENE" and component == "inspectable")
        candidate = fn
    end
    function env.AddPrefabPostInit(prefab, callback)
        assert(not hook and prefab == "my_target")
        hook = callback
    end
    function env.ActionHandler(action, state)
        assert(action and action == env.ACTIONS.MY_ACTION and state == "doshortaction")
        return state
    end
    function env.AddStategraphActionHandler(graph, handler)
        assert(not handlers[graph])
        handlers[graph] = handler
    end
    -- Register before the world exists, as during normal mod loading.
    env.modimport("modmain")
    assert(handlers.wilson and handlers.wilson_client and candidate and hook)
    env.TheWorld = {ismastersim = master}
    local valid, calls, allow = true, 0, true
    local doer = {IsValid = function() return true end}
    local target = {components = {inspectable = {}}, tags = {}}
    function target:IsValid() return valid end
    function target:AddTag(tag) self.tags[tag] = true end
    function target:HasTag(tag) return self.tags[tag] end
    function target:AddComponent(name)
        assert(master and name == "my_mod_target" and not self.components[name])
        self.components[name] = {TryActivate = function(_, actor)
            assert(actor == doer)
            calls = calls + 1
            return allow
        end}
    end
    local action, prior = env.ACTIONS.MY_ACTION, {}
    assert(action.rmb)
    local actions = {prior}
    candidate(target, doer, actions, true)
    assert(#actions == 1)
    hook(target)
    hook(target) -- Existing components must survive the hook.
    assert(target:HasTag("my_mod_target") and (target.components.my_mod_target ~= nil) == master)
    candidate(target, doer, actions, false)
    assert(#actions == 1)
    candidate(target, doer, actions, true)
    assert(#actions == 2 and actions[1] == prior and actions[2] == action)
    local act = {target = target, doer = doer}
    local component = target.components.my_mod_target
    target.components.my_mod_target = nil
    assert(not action.fn(act))
    target.components.my_mod_target = component
    valid = false
    assert(not action.fn(act))
    valid, target.tags.my_mod_target = true, nil
    assert(not action.fn(act) and calls == 0)
    target:AddTag("my_mod_target")
    if master then
        assert(action.fn(act) and calls == 1)
        allow = false
        assert(not action.fn(act) and calls == 2)
    else
        target.components = nil -- Client code must not consult server components.
        assert(not action.fn(act) and calls == 0)
    end
    return action.str
end
assert(simulate("zh", true) ~= simulate("en", false))
"""


class ActionTemplateTests(unittest.TestCase):
    @unittest.skipUnless(LUA, "requires a Lua interpreter")
    def test_target_component(self):
        harness = """
        function Class(init)
            return setmetatable({}, {__call = function(methods, inst)
                local obj = setmetatable({}, {__index = methods})
                init(obj, inst)
                return obj
            end})
        end
        local Target = dofile("my_mod_target.lua")
        local inst, doer, inRange, count = {}, {}, false, 0
        function doer:IsNear(other, distance)
            assert(other == inst and distance == 3)
            return inRange
        end
        function inst:PushEvent(name, data)
            assert(name == "my_mod_activated" and data.doer == doer)
            count = count + 1
        end
        local component = Target(inst)
        assert(not component:TryActivate(doer) and count == 0)
        inRange = true
        assert(component:TryActivate(doer) and count == 1)
        """
        result = subprocess.run([LUA, "-"], input=harness.encode(), cwd=ASSETS / "scripts/components",
                                capture_output=True, timeout=10,
                                env={k: v for k, v in os.environ.items() if not k.startswith("LUA_INIT")})
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))

    def test_action_imports(self):
        for name, expected in {
            "modmain": ["main/init", "main/language", "main/actions", "main/prefabs", "main/stategraphs"],
            "main/actions": ["postinit/componentactions"],
            "main/prefabs": ["postinit/prefabs/my_target"],
            "main/stategraphs": ["postinit/stategraphs/SGwilson", "postinit/stategraphs/SGwilson_client"],
        }.items():
            tokens, issues = lex(template(name))
            self.assertEqual(issues, [])
            self.assertEqual([literal(args[0]) for fn, _, args in simple_calls(tokens)
                              if fn == "modimport"], expected)
        tokens, issues = lex(template("postinit/componentactions"))
        self.assertEqual(issues, [])
        self.assertEqual(sum(t[:2] == ("word", "orderedPairs") for t in tokens), 2)

    @unittest.skipUnless(LUA, "requires a Lua interpreter")
    def test_registration_collection_and_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("modmain", "main/init", "main/language", "main/string_zh", "main/string_en",
                         "main/actions", "main/prefabs", "postinit/prefabs/my_target",
                         "main/stategraphs", "postinit/componentactions",
                         "postinit/stategraphs/SGwilson", "postinit/stategraphs/SGwilson_client"):
                dest = Path(tmp) / (name + ".lua")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(template(name), encoding="utf-8")
            result = subprocess.run([LUA, "-"], input=HARNESS.encode(), cwd=tmp, capture_output=True,
                                    env={k: v for k, v in os.environ.items() if not k.startswith("LUA_INIT")},
                                    timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
