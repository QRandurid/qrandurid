"""Explicit account/RPC responses for browser presentation tests.

These fixtures test the browser contract, not database authorization or GPS trust.
Real transaction, reward and permission rules are covered by test_database.py.
"""


def player(page, progress):
    page.wait_for_function('!Accounts.initializing')
    page.evaluate('''(progress) => {
      Accounts.user = {id:'browser-player', email:'player@example.test'};
      Accounts.loading = false;
      Accounts.initializing = false;
      Accounts.generation++;
      Accounts.client.rpc = async (name, parameters) => {
        if (name==='qrandurid_leaderboard') return {data:[],error:null};
        window.visitCalls.push({name, parameters});
        return structuredClone(window.visitReply);
      };
      window.visitCalls = [];
      window.visitReply = {data:null,error:{message:'Test response not configured'}};
      Accounts.apply(progress);
    }''', progress)


def reply(page, progress=None, error=None, replayed=False, reward=None, unlocked=None):
    page.evaluate('''(response) => { window.visitReply = response; }''',
                  {'error': error, 'data': None if error else {
                      'progress': progress, 'replayed': replayed, 'reward': reward,
                      'unlocked': unlocked or []}})
